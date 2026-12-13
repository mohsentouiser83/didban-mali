"""Identity, membership, and company-scoped access invariants (Stage 1)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from didban.access import service
from didban.access.service import Actor, CompanyAccess
from didban.persistence.database import transaction

PASSPHRASE = "correct horse battery staple"
WRONG_PASSPHRASE = "wrong passphrase!"


@dataclass
class World:
    admin: Actor
    users: dict[str, Actor]
    company_id: uuid.UUID
    members: dict[str, uuid.UUID]


@contextmanager
def acting(actor: Actor, company_id: uuid.UUID) -> Iterator[tuple[Session, CompanyAccess]]:
    with transaction() as session:
        yield session, service.load_access(session, actor, company_id)


def _version(actor: Actor, company_id: uuid.UUID, membership_id: uuid.UUID) -> int:
    with acting(actor, company_id) as (session, access):
        return service.get_member(session, access, membership_id).member.version


@pytest.fixture
def world() -> World:
    with transaction() as session:
        admin = service.bootstrap(
            session,
            organization_name="Didban Test",
            email="Admin@Example.com",
            display_name="Admin",
            passphrase=PASSPHRASE,
        )
    with transaction() as session:
        users = {
            name: service.create_user(
                session,
                admin,
                email=f"{name}@example.com",
                display_name=name.title(),
                passphrase=PASSPHRASE,
            )
            for name in ("owner", "finance", "advisor", "viewer", "outsider")
        }
    with transaction() as session:
        company = service.create_company(session, admin, name="Alpha Trading", profile="commercial")
    roles = {
        "owner": "owner",
        "finance": "finance_manager",
        "advisor": "advisor",
        "viewer": "viewer",
    }
    with acting(admin, company.company_id) as (session, access):
        members = {
            name: service.add_member(
                session, access, email=f"{name}@example.com", role=role
            ).member.membership_id
            for name, role in roles.items()
        }
    return World(admin, users, company.company_id, members)


def test_bootstrap_runs_once(world: World) -> None:
    assert world.admin.email == "admin@example.com"
    with pytest.raises(service.ConflictError), transaction() as session:
        service.bootstrap(
            session,
            organization_name="Second",
            email="other@example.com",
            display_name="Other",
            passphrase=PASSPHRASE,
        )


def test_only_admins_create_users_and_companies(world: World) -> None:
    owner = world.users["owner"]
    with pytest.raises(service.PermissionDeniedError), transaction() as session:
        service.create_company(session, owner, name="Beta", profile="commercial")
    with pytest.raises(service.PermissionDeniedError), transaction() as session:
        service.create_user(
            session, owner, email="x@example.com", display_name="X", passphrase=PASSPHRASE
        )


def test_authentication_lock_and_session_lifecycle(world: World) -> None:
    start = datetime.now(UTC)
    for _ in range(service.LOCK_THRESHOLD - 1):
        with transaction() as session:
            result = service.authenticate(
                session, email="owner@example.com", passphrase=WRONG_PASSPHRASE, now=start
            )
        assert result.status == "invalid"
    with transaction() as session:
        result = service.authenticate(
            session, email="owner@example.com", passphrase=WRONG_PASSPHRASE, now=start
        )
    assert result.status == "locked"
    with transaction() as session:
        result = service.authenticate(
            session, email="owner@example.com", passphrase=PASSPHRASE, now=start
        )
    assert result.status == "locked"

    later = start + service.LOCK_DURATION + timedelta(seconds=1)
    with transaction() as session:
        result = service.authenticate(
            session, email=" OWNER@example.com ", passphrase=PASSPHRASE, now=later
        )
    assert result.status == "ok"
    assert result.token
    with transaction() as session:
        actor = service.resolve_session(session, result.token, now=later)
    assert actor is not None
    assert actor.user_id == world.users["owner"].user_id

    idle = later + service.SESSION_IDLE_TIMEOUT + timedelta(seconds=1)
    with transaction() as session:
        assert service.resolve_session(session, result.token, now=idle) is None
    with transaction() as session:
        service.revoke_session(session, actor)
    with transaction() as session:
        assert service.resolve_session(session, result.token, now=later) is None


def test_unknown_account_is_indistinguishable_from_wrong_passphrase(world: World) -> None:
    with transaction() as session:
        result = service.authenticate(session, email="nobody@example.com", passphrase=PASSPHRASE)
    assert result.status == "invalid"
    assert result.token is None


def test_non_members_cannot_reach_company(world: World) -> None:
    with pytest.raises(service.NotFoundError), transaction() as session:
        service.load_access(session, world.users["outsider"], world.company_id)
    with transaction() as session:
        companies = service.list_companies(session, world.users["outsider"])
    assert companies == []


def test_company_scope_isolates_members(world: World) -> None:
    with transaction() as session:
        other = service.create_company(session, world.admin, name="Beta", profile="manufacturing")
    with acting(world.admin, other.company_id) as (session, access):
        assert service.list_members(session, access) == []
        with pytest.raises(service.NotFoundError):
            service.get_member(session, access, world.members["owner"])
    with pytest.raises(service.NotFoundError), transaction() as session:
        service.load_access(session, world.users["owner"], other.company_id)


def test_admin_without_membership_has_no_financial_authority(world: World) -> None:
    with acting(world.admin, world.company_id) as (_session, access):
        assert access.can("members", "edit")
        assert not access.can("journals", "post")
        assert not access.can("reports", "approve")
        assert not access.can("payroll", "view")


def test_role_defaults_follow_financial_authority(world: World) -> None:
    with acting(world.users["finance"], world.company_id) as (_s, access):
        assert access.can("journals", "post")
        assert access.can("reports", "approve")
        assert access.can("payroll", "view")
    with acting(world.users["owner"], world.company_id) as (_s, access):
        assert not access.can("journals", "post")
        assert not access.can("reports", "approve")
        assert not access.can("payroll", "view")
    with acting(world.users["viewer"], world.company_id) as (_s, access):
        assert access.can("journals", "view")
        assert not access.can("journals", "export")


def test_member_override_takes_precedence(world: World) -> None:
    membership = world.members["finance"]
    version = _version(world.users["owner"], world.company_id, membership)
    with acting(world.users["owner"], world.company_id) as (session, access):
        detail = service.set_override(
            session,
            access,
            membership,
            version=version,
            module="journals",
            action="post",
            effect="deny",
        )
    entry = next(p for p in detail.permissions if (p.module, p.action) == ("journals", "post"))
    assert entry.role_default and entry.override == "deny" and not entry.effective
    with acting(world.users["finance"], world.company_id) as (_s, access):
        assert not access.can("journals", "post")
        assert access.can("journals", "approve")


def test_report_approval_is_granted_only_by_current_owner(world: World) -> None:
    advisor = world.members["advisor"]
    for actor in (world.users["finance"], world.admin):
        version = _version(world.admin, world.company_id, advisor)
        with (
            pytest.raises(service.PermissionDeniedError),
            acting(actor, world.company_id) as (
                session,
                access,
            ),
        ):
            service.set_override(
                session,
                access,
                advisor,
                version=version,
                module="reports",
                action="approve",
                effect="allow",
            )
    version = _version(world.admin, world.company_id, advisor)
    with acting(world.users["owner"], world.company_id) as (session, access):
        service.set_override(
            session,
            access,
            advisor,
            version=version,
            module="reports",
            action="approve",
            effect="allow",
        )
    with acting(world.users["advisor"], world.company_id) as (_s, access):
        assert access.can("reports", "approve")
    with acting(world.admin, world.company_id) as (session, access):
        events = [e.event for e in service.list_audit(session, access)]
    assert "member.permission_changed" in events


def test_owner_cannot_grant_report_approval_to_self(world: World) -> None:
    owner = world.members["owner"]
    version = _version(world.admin, world.company_id, owner)
    with (
        pytest.raises(service.PermissionDeniedError),
        acting(world.users["owner"], world.company_id) as (session, access),
    ):
        service.set_override(
            session,
            access,
            owner,
            version=version,
            module="reports",
            action="approve",
            effect="allow",
        )


def test_viewer_never_receives_payroll(world: World, owner_engine) -> None:
    viewer = world.members["viewer"]
    version = _version(world.admin, world.company_id, viewer)
    with (
        pytest.raises(service.InvalidInputError),
        acting(world.admin, world.company_id) as (
            session,
            access,
        ),
    ):
        service.set_override(
            session,
            access,
            viewer,
            version=version,
            module="payroll",
            action="view",
            effect="allow",
        )
    with pytest.raises(IntegrityError), owner_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('didban.company_id', :c, true)"), {"c": str(world.company_id)}
        )
        conn.execute(
            text(
                "INSERT INTO permission_overrides"
                " (company_id, membership_id, module, action, effect, granted_by)"
                " VALUES (:c, :m, 'payroll', 'view', 'allow', :u)"
            ),
            {"c": world.company_id, "m": viewer, "u": world.admin.user_id},
        )


def test_role_change_to_viewer_removes_payroll_grant(world: World) -> None:
    advisor = world.members["advisor"]
    version = _version(world.admin, world.company_id, advisor)
    with acting(world.admin, world.company_id) as (session, access):
        service.set_override(
            session,
            access,
            advisor,
            version=version,
            module="payroll",
            action="view",
            effect="allow",
        )
    version = _version(world.admin, world.company_id, advisor)
    with acting(world.admin, world.company_id) as (session, access):
        detail = service.update_member(session, access, advisor, version=version, role="viewer")
    assert detail.member.role == "viewer"
    payroll = [p for p in detail.permissions if p.module == "payroll"]
    assert all(not p.effective and p.override is None for p in payroll)


def test_privileged_roles_need_owner_or_admin(world: World) -> None:
    viewer = world.members["viewer"]
    version = _version(world.admin, world.company_id, viewer)
    with (
        pytest.raises(service.PermissionDeniedError),
        acting(world.users["finance"], world.company_id) as (session, access),
    ):
        service.update_member(session, access, viewer, version=version, role="finance_manager")
    with acting(world.users["owner"], world.company_id) as (session, access):
        detail = service.update_member(session, access, viewer, version=version, role="advisor")
    assert detail.member.role == "advisor"


def test_members_cannot_change_their_own_access(world: World) -> None:
    owner = world.members["owner"]
    version = _version(world.admin, world.company_id, owner)
    with (
        pytest.raises(service.PermissionDeniedError),
        acting(world.users["owner"], world.company_id) as (session, access),
    ):
        service.update_member(session, access, owner, version=version, role="finance_manager")


def test_stale_version_is_rejected(world: World) -> None:
    viewer = world.members["viewer"]
    version = _version(world.admin, world.company_id, viewer)
    with acting(world.admin, world.company_id) as (session, access):
        service.update_member(session, access, viewer, version=version, role="advisor")
    with (
        pytest.raises(service.ConflictError),
        acting(world.admin, world.company_id) as (
            session,
            access,
        ),
    ):
        service.update_member(session, access, viewer, version=version, role="owner")


def test_branch_scope_limits_visible_branches(world: World) -> None:
    with acting(world.admin, world.company_id) as (session, access):
        north = service.create_branch(session, access, code="N1", name="North")
        service.create_branch(session, access, code="S1", name="South")
    viewer = world.members["viewer"]
    version = _version(world.admin, world.company_id, viewer)
    with acting(world.admin, world.company_id) as (session, access):
        service.update_member(
            session,
            access,
            viewer,
            version=version,
            branch_scope="selected",
            branch_ids=[north.id],
        )
    with acting(world.users["viewer"], world.company_id) as (session, access):
        assert [b.code for b in service.list_branches(session, access)] == ["N1"]


def test_access_audit_is_append_only(world: World) -> None:
    with pytest.raises(ProgrammingError), transaction(world.company_id) as session:
        session.execute(text("UPDATE access_audit_events SET event = 'tampered'"))


def test_authorize_user_rechecks_current_membership(world: World) -> None:
    viewer = world.members["viewer"]
    version = _version(world.admin, world.company_id, viewer)
    with acting(world.admin, world.company_id) as (session, access):
        service.update_member(session, access, viewer, version=version, is_active=False)
    with pytest.raises(service.NotFoundError), transaction() as session:
        service.authorize_user(
            session,
            user_id=world.users["viewer"].user_id,
            company_id=world.company_id,
            module="journals",
            action="view",
        )
