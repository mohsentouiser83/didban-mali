"""Company settings changes under D24: versions, identity, calendar, and access."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from didban.access import service as access_service
from didban.access.service import Actor, CompanyAccess
from didban.company import service
from didban.errors import ConflictError, InvalidInputError, PermissionDeniedError
from didban.persistence.database import transaction
from didban.persistence.models import AccessAuditEvent, DocumentNumberSeries

PASSPHRASE = "correct horse battery staple"
TIR = 4


@dataclass
class World:
    admin: Actor
    owner: Actor
    viewer: Actor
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
            for name in ("owner", "viewer")
        }
    with transaction() as session:
        company = access_service.create_company(session, admin, name="Alpha", profile="commercial")
    with acting(admin, company.company_id) as (session, access):
        for name in ("owner", "viewer"):
            access_service.add_member(
                session, access, email=f"{name}@example.com", profile_ids=[name]
            )
    return World(admin, users["owner"], users["viewer"], company.company_id)


def _current(world: World, actor: Actor | None = None) -> tuple[int, service.SettingsInput]:
    with acting(actor or world.owner, world.company_id) as (session, access):
        settings = service.current_settings(session, access)
        return settings.version, service.settings_input(settings)


def _update(world: World, version: int, data: service.SettingsInput, actor: Actor | None = None):
    with acting(actor or world.owner, world.company_id) as (session, access):
        return service.update_settings(session, access, version=version, data=data)


def test_change_creates_a_version_and_snapshot(world: World) -> None:
    version, data = _current(world)
    assert version == 1
    changed = _update(world, version, replace(data, display_unit="IRT", phone=" 021-1234 "))
    assert (changed.version, changed.display_unit, changed.phone) == (2, "IRT", "021-1234")
    assert _update(world, 2, replace(data, display_unit="IRT", phone="021-1234")).version == 2
    with acting(world.owner, world.company_id) as (session, access):
        assert service.settings_version(session, access, 1)["display_unit"] == "IRR"
        assert service.settings_version(session, access, 2)["display_unit"] == "IRT"
    with transaction(world.company_id) as session:
        events = session.scalars(
            select(AccessAuditEvent).where(AccessAuditEvent.event == "company_settings.changed")
        ).all()
    assert [e.detail for e in events] == [{"version": 2, "fields": ["display_unit", "phone"]}]


def test_stale_version_is_rejected(world: World) -> None:
    version, data = _current(world)
    _update(world, version, replace(data, phone="021"))
    with pytest.raises(ConflictError):
        _update(world, version, replace(data, phone="022"))


def test_identifiers_are_normalized_and_validated(world: World) -> None:
    version, data = _current(world)
    legal = _update(
        world,
        version,
        replace(
            data,
            national_id="۱۰۱۲۳۴۵۶۷۸۹",
            registration_number="12345",
            economic_code="411111111111",
            postal_code="12345-67890",
        ),
    )
    assert (legal.national_id, legal.postal_code) == ("10123456789", "1234567890")
    with pytest.raises(InvalidInputError) as error:
        _update(world, legal.version, replace(data, national_id="123"))
    assert error.value.field_name == "national_id"
    with pytest.raises(InvalidInputError) as error:
        _update(world, legal.version, replace(data, legal_name="  "))
    assert error.value.field_name == "legal_name"


def test_switching_entity_type_keeps_only_its_identifiers(world: World) -> None:
    version, data = _current(world)
    legal = _update(world, version, replace(data, national_id="10123456789"))
    natural = _update(
        world,
        legal.version,
        replace(
            data,
            entity_type="natural",
            national_id="10123456789",
            owner_national_code="0012345678",
        ),
    )
    assert (natural.national_id, natural.owner_national_code) == (None, "0012345678")


def test_fiscal_start_changes_only_before_the_calendar_locks(world: World) -> None:
    version, data = _current(world)
    moved = _update(world, version, replace(data, fiscal_year_start_month=TIR))
    with acting(world.owner, world.company_id) as (session, access):
        service.lock_fiscal_calendar(session, access)
        service.lock_fiscal_calendar(session, access)
    locked_version, locked = _current(world)
    assert locked_version == moved.version + 1
    with pytest.raises(ConflictError) as error:
        _update(world, locked_version, replace(locked, fiscal_year_start_month=1))
    assert error.value.field_name == "fiscal_year_start_month"
    still_locked = _update(world, locked_version, replace(locked, phone="021"))
    assert (still_locked.fiscal_calendar_locked, still_locked.fiscal_year_start_month) == (
        True,
        TIR,
    )


def test_viewer_reads_but_cannot_change(world: World) -> None:
    version, data = _current(world, world.viewer)
    with pytest.raises(PermissionDeniedError):
        _update(world, version, replace(data, phone="021"), world.viewer)


@pytest.mark.parametrize(
    ("field", "value"),
    [("entity_type", "group"), ("display_unit", "USD"), ("fiscal_year_start_month", 13)],
)
def test_unsupported_choices_name_their_field(world: World, field: str, value: object) -> None:
    version, data = _current(world)
    with pytest.raises(InvalidInputError) as error:
        _update(world, version, replace(data, **{field: value}))
    assert error.value.field_name == field


TODAY = date(2026, 12, 13)  # 22 Azar 1405


def _branch(world: World, code: str = "TEH01") -> uuid.UUID:
    with acting(world.owner, world.company_id) as (session, access):
        return access_service.create_branch(session, access, code=code, name="Tehran").id


def _tax_unit(world: World, branch_id: uuid.UUID, version: int, code: str, actor=None):
    with acting(actor or world.owner, world.company_id) as (session, access):
        return service.set_tax_unit(
            session,
            access,
            branch_id,
            version=version,
            data=service.TaxUnitInput(code, "1234567890", "Tehran"),
        )


def test_branch_tax_unit_is_versioned_and_unique(world: World) -> None:
    tehran, karaj = _branch(world), _branch(world, "KRJ01")
    created = _tax_unit(world, tehran, 0, "\u06f0\u06f0\u06f1")  # Persian 001
    assert (created.tax_branch_code, created.version) == ("001", 1)
    assert _tax_unit(world, tehran, 1, "001").version == 1
    assert _tax_unit(world, tehran, 1, "002").version == 2
    with pytest.raises(ConflictError):
        _tax_unit(world, tehran, 1, "003")
    with pytest.raises(ConflictError) as error:
        _tax_unit(world, karaj, 0, "002")
    assert error.value.field_name == "tax_branch_code"
    with pytest.raises(InvalidInputError) as error:
        _tax_unit(world, karaj, 0, "A1")
    assert error.value.field_name == "tax_branch_code"
    with pytest.raises(access_service.NotFoundError):
        _tax_unit(world, uuid.uuid4(), 0, "009")
    with acting(world.viewer, world.company_id) as (session, access):
        assert [u.tax_branch_code for u in service.list_tax_units(session, access)] == ["002"]
    with pytest.raises(PermissionDeniedError):
        _tax_unit(world, karaj, 0, "004", world.viewer)


def _series(world: World, year: int = 1405) -> service.SeriesView:
    with acting(world.owner, world.company_id) as (session, access):
        return service.list_series(session, access, year)[0]


def _set_series(world: World, version: int, prefix: str, digits: int, year: int = 1405, actor=None):
    with acting(actor or world.owner, world.company_id) as (session, access):
        return service.update_series(
            session, access, "journal", year, version=version, prefix=prefix, digits=digits
        )


def test_series_changes_until_the_first_number(world: World) -> None:
    default = _series(world)
    assert (default.prefix, default.digits, default.version, default.locked) == ("JV", 6, 0, False)
    with transaction(world.company_id) as session:
        assert session.scalar(select(func.count()).select_from(DocumentNumberSeries)) == 0
    changed = _set_series(world, 0, " sj ", 4)
    assert (changed.prefix, changed.digits, changed.version) == ("SJ", 4, 2)
    with pytest.raises(ConflictError):
        _set_series(world, 0, "SK", 4)
    for bad_prefix, bad_digits, field in (("1A", 4, "prefix"), ("SJ", 2, "digits")):
        with pytest.raises(InvalidInputError) as error:
            _set_series(world, 2, bad_prefix, bad_digits)
        assert error.value.field_name == field
    with acting(world.owner, world.company_id) as (session, access):
        assert service.issue_number(session, access, "journal", TODAY).text == "SJ-1405-0001"
    assert _series(world).locked
    with pytest.raises(ConflictError) as error:
        _set_series(world, 2, "SK", 4)
    assert error.value.field_name == "prefix"
    inherited = _series(world, 1406)
    assert (inherited.prefix, inherited.digits, inherited.version) == ("SJ", 4, 0)
    with pytest.raises(PermissionDeniedError):
        _set_series(world, 0, "SK", 4, 1406, world.viewer)



def test_operational_numbers_are_independent_and_idempotent(world: World) -> None:
    source_id = uuid.uuid4()
    with acting(world.owner, world.company_id) as (session, access):
        saved = service.update_series(session, access, "sales_invoice", 1405,
                                      version=0, prefix="INV", digits=4)
        assert saved.configured
        first = service.issue_document_number(session, access, "sales_invoice", source_id, TODAY)
        assert first == "INV-1405-0001"
        assert service.issue_document_number(
            session, access, "sales_invoice", source_id, TODAY
        ) == first
        assert service.issue_document_number(
            session, access, "purchase_receipt", uuid.uuid4(), TODAY
        ) == "0001"
        assert service.document_number(
            session, world.company_id, "sales_invoice", source_id
        ) == first
    with acting(world.owner, world.company_id) as (session, access):
        series = {row.document_type: row for row in service.list_series(session, access, 1405)}
        assert series["sales_invoice"].locked and series["sales_invoice"].last_number == 1
        assert series["purchase_receipt"].last_number == 1
        assert series["journal"].last_number == 0


def test_letterhead_footer_is_versioned(world: World) -> None:
    with acting(world.owner, world.company_id) as (session, access):
        initial = service.current_settings(session, access)
        assert initial.letterhead_footer is None
        version = initial.version
        changed = service.update_letterhead_footer(
            session, access, version=version, footer="پاورقی",
        )
        assert (changed.version, changed.letterhead_footer) == (version + 1, "پاورقی")
        assert service.update_letterhead_footer(
            session, access, version=changed.version, footer="پاورقی",
        ).version == version + 1
        assert service.settings_version(session, access, version)["letterhead_footer"] is None
        with pytest.raises(ConflictError):
            service.update_letterhead_footer(session, access, version=version, footer="دیگر")
        with pytest.raises(InvalidInputError) as error:
            service.update_letterhead_footer(
                session, access, version=changed.version, footer="x" * 501,
            )
        assert error.value.field_name == "letterhead_footer"
    with acting(world.viewer, world.company_id) as (session, access):
        with pytest.raises(PermissionDeniedError):
            service.update_letterhead_footer(session, access, version=version + 1, footer=None)
