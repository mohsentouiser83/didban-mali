"""Identity, membership, and company-scoped access invariants (Stage 1)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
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
                session, access, email=f"{name}@example.com", profile_ids=[role]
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


def test_default_accesses_only_grant_configured_permissions(world: World) -> None:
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


def test_assignments_control_independent_authorities(world: World) -> None:
    membership = world.members["viewer"]
    with acting(world.admin, world.company_id) as (session, access):
        report = service.save_access_profile(
            session, access, name="Report approval", permissions=[("reports", "approve")]
        )
        payroll = service.save_access_profile(
            session, access, name="Payroll", permissions=[("payroll", "view")]
        )
        ids = [report.id, payroll.id]
    with acting(world.users["owner"], world.company_id) as (session, access):
        with pytest.raises(service.PermissionDeniedError):
            service.assign_access_profiles(session, access, membership, version=1, profile_ids=ids)
    with acting(world.admin, world.company_id) as (session, access):
        detail = service.assign_access_profiles(
            session, access, membership, version=1, profile_ids=ids
        )
    with acting(world.users["viewer"], world.company_id) as (_s, access):
        assert access.can("reports", "approve") and access.can("payroll", "view")
        assert not access.can("journals", "post")
    with acting(world.admin, world.company_id) as (session, access):
        service.assign_access_profiles(
            session, access, membership, version=detail.member.version, profile_ids=[]
        )
    with acting(world.users["viewer"], world.company_id) as (_s, access):
        assert not access.permissions


def test_members_cannot_change_their_own_access(world: World) -> None:
    member = world.members["owner"]
    with (
        pytest.raises(service.PermissionDeniedError),
        acting(world.users["owner"], world.company_id) as (session, access),
    ):
        service.assign_access_profiles(
            session, access, member, version=1, profile_ids=["finance_manager"]
        )


def test_stale_version_is_rejected(world: World) -> None:
    member = world.members["viewer"]
    with acting(world.admin, world.company_id) as (session, access):
        service.assign_access_profiles(session, access, member, version=1, profile_ids=["advisor"])
    with (
        pytest.raises(service.ConflictError),
        acting(world.admin, world.company_id) as (session, access),
    ):
        service.assign_access_profiles(session, access, member, version=1, profile_ids=["owner"])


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
