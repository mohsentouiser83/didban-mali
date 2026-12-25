"""Chart of accounts under D25: template, roles, invariants, and access."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from didban.access import service as access_service
from didban.access.service import Actor, CompanyAccess
from didban.errors import ConflictError, InvalidInputError, PermissionDeniedError
from didban.ledger import chart
from didban.persistence.database import transaction
from didban.persistence.models import AccessAuditEvent, ChartAccount, ChartAccountRole

PASSPHRASE = "correct horse battery staple"


@dataclass
class World:
    admin: Actor
    owner: Actor
    viewer: Actor
    manager: Actor
    company_id: uuid.UUID


@contextmanager
def acting(actor: Actor, company_id: uuid.UUID) -> Iterator[tuple[Session, CompanyAccess]]:
    with transaction() as session:
        yield session, access_service.load_access(session, actor, company_id)


@pytest.fixture
def world() -> World:
    with transaction() as session:
        admin = access_service.bootstrap(
            session,
            organization_name="Didban Test",
            email="admin@example.com",
            display_name="Admin",
            passphrase=PASSPHRASE,
        )
    with transaction() as session:
        users = {
            name: access_service.create_user(
                session,
                admin,
                email=f"{name}@example.com",
                display_name=name.title(),
                passphrase=PASSPHRASE,
            )
            for name in ("owner", "viewer", "manager")
        }
    with transaction() as session:
        company = access_service.create_company(session, admin, name="Alpha", profile="commercial")
    roles = {"owner": "owner", "viewer": "viewer", "manager": "finance_manager"}
    with acting(admin, company.company_id) as (session, access):
        for name, role in roles.items():
            access_service.add_member(
                session, access, email=f"{name}@example.com", profile_ids=[role],
            )
    return World(
        admin, users["owner"], users["viewer"], users["manager"], company.company_id
    )


def _build(world: World, actor: Actor | None = None) -> None:
    with acting(actor or world.manager, world.company_id) as (session, access):
        chart.create_chart_from_template(session, access, template_code="commercial")


def _accounts(world: World) -> dict[str, ChartAccount]:
    with acting(world.viewer, world.company_id) as (session, access):
        return {a.code: a for a in chart.list_accounts(session, access)}


def _roles(world: World) -> dict[str, ChartAccountRole]:
    with acting(world.viewer, world.company_id) as (session, access):
        return {r.role: r for r in chart.list_roles(session, access)}


def test_commercial_template_follows_d25() -> None:
    template = chart.load_template("commercial")
    levels = [a.level for a in template.accounts]
    assert (levels.count("group"), levels.count("general"), levels.count("subsidiary")) == (
        9,
        34,
        91,
    )
    by_code = {a.code: a for a in template.accounts}
    # Asset categories in the fixed assets package choose these accounts.
    for code in ("20101", "20104", "20201", "20203", "20301", "20302"):
        assert by_code[code].role is None
    assert by_code["80206"].role == "depreciation_expense"
    assert by_code["10303"].detail1 == chart.DetailPosition("counterparty", True)
    assert by_code["10303"].detail2 == chart.DetailPosition("bank_account", True)


def test_template_validation_rejects_d25_violations() -> None:
    template = chart.load_template("commercial")
    accounts = list(template.accounts)
    index = next(i for i, a in enumerate(accounts) if a.code == "10102")
    cases = {
        "duplicate role": replace(accounts[index], role="cash"),
        "detail types must differ": replace(
            accounts[index],
            detail1=chart.DetailPosition("employee", True),
            detail2=chart.DetailPosition("employee", False),
        ),
        "second detail without first": replace(
            accounts[index], detail1=None, detail2=chart.DetailPosition("employee", True)
        ),
        "missing parent": replace(accounts[index], code="10902"),
    }
    for message, broken in cases.items():
        changed = [*accounts[:index], broken, *accounts[index + 1 :]]
        with pytest.raises(ValueError, match=message):
            chart.validate_template(replace(template, accounts=tuple(changed)))


def test_chart_is_built_once_with_its_origin_and_roles(world: World) -> None:
    _build(world)
    with acting(world.viewer, world.company_id) as (session, access):
        origin = chart.company_chart(session, access)
        assert origin is not None
        assert (origin.template_code, origin.template_version) == ("commercial", 2)
    accounts = _accounts(world)
    assert len(accounts) == 134
    assert accounts["10101"].parent_id == accounts["101"].id
    assert accounts["101"].parent_id == accounts["1"].id
    roles = _roles(world)
    assert len(roles) == 74
    assert roles["cash"].account_id == accounts["10101"].id
    with pytest.raises(ConflictError):
        _build(world)
    with transaction(world.company_id) as session:
        events = session.scalars(
            select(AccessAuditEvent).where(AccessAuditEvent.event == "chart_of_accounts.created")
        ).all()
    assert [e.detail for e in events] == [
        {"template": "commercial", "template_version": 2, "accounts": 134}
    ]


def test_viewer_can_read_but_not_build_or_remap(world: World) -> None:
    # Ownership and installation administration grant no chart authority.
    for actor in (world.viewer, world.owner, world.admin):
        with pytest.raises(PermissionDeniedError):
            _build(world, actor)
    _build(world)
    accounts, roles = _accounts(world), _roles(world)
    with acting(world.viewer, world.company_id) as (session, access):
        with pytest.raises(PermissionDeniedError):
            chart.set_role_account(
                session,
                access,
                role="cash",
                account_id=accounts["10102"].id,
                version=roles["cash"].version,
            )


def test_role_is_remapped_at_its_version(world: World) -> None:
    _build(world)
    accounts = _accounts(world)
    with acting(world.manager, world.company_id) as (session, access):
        changed = chart.set_role_account(
            session, access, role="cash", account_id=accounts["10102"].id, version=1
        )
        assert changed.version == 2
    with acting(world.manager, world.company_id) as (session, access):
        with pytest.raises(ConflictError):
            chart.set_role_account(
                session, access, role="cash", account_id=accounts["10103"].id, version=1
            )
    with acting(world.manager, world.company_id) as (session, access):
        with pytest.raises(InvalidInputError) as error:
            chart.set_role_account(
                session, access, role="cash", account_id=accounts["101"].id, version=2
            )
        assert error.value.field_name == "account_id"
    assert _roles(world)["cash"].account_id == accounts["10102"].id


def test_database_keeps_codes_fixed_after_posting(world: World) -> None:
    _build(world)
    accounts = _accounts(world)
    cash = accounts["10101"].id
    with transaction(world.company_id) as session:
        session.execute(update(ChartAccount).where(ChartAccount.id == cash).values(code="10109"))
    with transaction(world.company_id) as session:
        session.execute(
            update(ChartAccount).where(ChartAccount.id == cash).values(has_postings=True)
        )
    for values in ({"code": "10108"}, {"has_postings": False}):
        with pytest.raises(DBAPIError), transaction(world.company_id) as session:
            session.execute(update(ChartAccount).where(ChartAccount.id == cash).values(**values))


def test_database_rejects_codes_outside_the_parent(world: World) -> None:
    _build(world)
    accounts = _accounts(world)
    cases = (
        {"code": "20109", "parent_id": accounts["101"].id},
        {"code": "10100", "parent_id": accounts["101"].id},
        {"code": "10109", "parent_id": accounts["1"].id},
    )
    for values in cases:
        with pytest.raises(DBAPIError), transaction(world.company_id) as session:
            session.add(
                ChartAccount(
                    id=uuid.uuid4(),
                    company_id=world.company_id,
                    level="subsidiary",
                    title="Test",
                    normal_balance="debit",
                    updated_by=world.admin.user_id,
                    **values,
                )
            )
            session.flush()
    with pytest.raises(DBAPIError), transaction(world.company_id) as session:
        session.execute(
            update(ChartAccountRole)
            .where(ChartAccountRole.role == "cash")
            .values(account_id=accounts["101"].id)
        )


def test_chart_is_isolated_per_company(world: World) -> None:
    _build(world)
    with transaction() as session:
        other = access_service.create_company(
            session, world.admin, name="Beta", profile="commercial"
        )
    with transaction(other.company_id) as session:
        assert session.scalar(select(func.count()).select_from(ChartAccount)) == 0
        assert session.scalar(select(func.count()).select_from(ChartAccountRole)) == 0
