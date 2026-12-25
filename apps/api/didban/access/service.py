"""Application services for identity, companies, branches, and memberships.

Every function receives a SQLAlchemy session inside a transaction owned by the
caller. Company-scoped functions set the PostgreSQL company scope before they
touch company-scoped tables, so row-level security backs up the service checks.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.orm import Session, aliased

from didban.access import passphrase as pw
from didban.access.entities import expand_legacy_permissions, parent_module
from didban.access.permissions import (
    CATALOG,
    DEFAULT_ACCESSES,
    MODULE_LABELS,
    PAYROLL_MODULE,
    TRADE_ORDER_DRAFT_CREATED,
    TRADE_ORDER_MODULES,
    Permission,
    is_supported,
)
from didban.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
)
from didban.persistence.database import set_company_scope
from didban.persistence.models import (
    AccessAuditEvent,
    AccessProfile,
    AuthSession,
    Branch,
    Company,
    Membership,
    MembershipBranch,
    MembershipProfile,
    Organization,
    User,
)
from didban.settings import get_settings

SESSION_IDLE_TIMEOUT: Final = timedelta(hours=8)
SESSION_ABSOLUTE_LIFETIME: Final = timedelta(days=7)
SESSION_TOUCH_INTERVAL: Final = timedelta(minutes=1)
LOCK_THRESHOLD: Final = 5
LOCK_DURATION: Final = timedelta(minutes=15)
MAX_TOKEN_LENGTH: Final = 128
MAX_EMAIL_LENGTH: Final = 254
PROFILES: Final = ("commercial", "manufacturing")
BRANCH_SCOPES: Final = ("all", "selected")

# Installation administration covers managing companies and access. Downloads
# are granted independently through an explicit company membership.
ADMIN_PERMISSIONS: Final[frozenset[Permission]] = expand_legacy_permissions(
    (module, action)
    for module in ("members", "branches", "company_settings")
    for action in CATALOG[module]
    if action != "export"
)


# --- Errors -------------------------------------------------------------------
# Defined in didban.errors and re-exported here for the access routes.


# --- Value types --------------------------------------------------------------


@dataclass(frozen=True)
class Actor:
    user_id: uuid.UUID
    email: str
    display_name: str
    is_installation_admin: bool
    session_id: uuid.UUID | None = None


@dataclass(frozen=True)
class CompanyAccess:
    company_id: uuid.UUID
    actor: Actor
    membership_id: uuid.UUID | None
    branch_scope: str
    branch_ids: frozenset[uuid.UUID]
    permissions: frozenset[Permission]
    permission_provenance: dict[Permission, dict[str, Any]] = field(default_factory=dict)
    entity_permissions_configured: bool = False
    profile_ids: tuple[str, ...] = ()
    profile_names: tuple[str, ...] = ()

    def can(self, module: str, action: str) -> bool:
        if parent_module(module) == PAYROLL_MODULE and module != PAYROLL_MODULE:
            if ("payroll", "view") not in self.permissions:
                return False
        if self.entity_permissions_configured:
            return (module, action) in self.permissions
        return (module, action) in expand_legacy_permissions(self.permissions)

    def require(self, module: str, action: str) -> None:
        if not self.can(module, action):
            raise PermissionDeniedError(f"missing permission {module}.{action}")

    def can_see_branch(self, branch_id: uuid.UUID) -> bool:
        if self.actor.is_installation_admin or self.branch_scope == "all":
            return True
        return branch_id in self.branch_ids


AuthStatus = Literal["ok", "invalid", "locked"]


@dataclass(frozen=True)
class AuthResult:
    status: AuthStatus
    token: str | None = None
    actor: Actor | None = None
    expires_at: datetime | None = None


@dataclass(frozen=True)
class CompanySummary:
    company_id: uuid.UUID
    name: str
    profile: str
    is_member: bool


@dataclass(frozen=True)
class MemberSummary:
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    branch_scope: str
    is_active: bool
    version: int
    profile_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class PermissionEntry:
    module: str
    label: str
    action: str
    profile_grant: bool
    effective: bool
    profile_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class MemberDetail:
    member: MemberSummary
    branch_ids: tuple[uuid.UUID, ...]
    permissions: tuple[PermissionEntry, ...] = field(default_factory=tuple)
    profile_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class AuditEntry:
    event_id: uuid.UUID
    event: str
    actor_email: str | None
    subject_email: str | None
    detail: dict[str, Any]
    created_at: datetime


# --- Helpers ------------------------------------------------------------------


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(UTC)


def _audit(
    session: Session,
    *,
    event: str,
    company_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    subject_id: uuid.UUID | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    session.add(
        AccessAuditEvent(
            id=uuid.uuid4(),
            company_id=company_id,
            actor_user_id=actor_id,
            subject_user_id=subject_id,
            event=event,
            detail=detail or {},
        )
    )


def record_audit(
    session: Session,
    access: CompanyAccess,
    *,
    event: str,
    detail: dict[str, Any] | None = None,
) -> None:
    """Record a company-scoped change by the current actor in the audit trail."""
    _audit(
        session,
        event=event,
        company_id=access.company_id,
        actor_id=access.actor.user_id,
        detail=detail,
    )


def _normalize_email(value: str) -> str:
    email = value.strip().lower()
    local, _, domain = email.partition("@")
    if (
        not local
        or not domain
        or "." not in domain
        or len(email) > MAX_EMAIL_LENGTH
        or " " in email
    ):
        raise InvalidInputError("invalid email address", field_name="email")
    return email


def _clean_text(value: str, *, field_name: str, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_length:
        raise InvalidInputError(
            f"{field_name} must be 1 to {max_length} characters", field_name=field_name
        )
    return cleaned


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _actor(user: User, session_id: uuid.UUID | None = None) -> Actor:
    return Actor(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_installation_admin=user.is_installation_admin,
        session_id=session_id,
    )


def _require_admin(actor: Actor) -> None:
    if not actor.is_installation_admin:
        raise PermissionDeniedError("installation administrator required")


def _summary(membership: Membership, user: User, profile_names: tuple[str, ...]) -> MemberSummary:
    return MemberSummary(
        membership_id=membership.id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        profile_names=profile_names,
        branch_scope=membership.branch_scope,
        is_active=membership.is_active,
        version=membership.version,
    )


# --- Installation and users ---------------------------------------------------


def is_initialized(session: Session) -> bool:
    return bool(session.scalar(select(func.count()).select_from(User)))


def bootstrap(
    session: Session, *, organization_name: str, email: str, display_name: str, passphrase: str
) -> Actor:
    """Create the organization and the first installation admin once."""
    session.execute(text("LOCK TABLE users IN EXCLUSIVE MODE"))
    if session.scalar(select(func.count()).select_from(User)):
        raise ConflictError("installation is already initialized")
    organization = Organization(
        id=uuid.uuid4(),
        name=_clean_text(organization_name, field_name="organization_name", max_length=200),
    )
    session.add(organization)
    user = _new_user(email, display_name, passphrase, is_admin=True)
    session.add(user)
    session.flush()
    _audit(
        session,
        event="installation.bootstrapped",
        company_id=None,
        actor_id=user.id,
        subject_id=user.id,
        detail={"organization_id": str(organization.id)},
    )
    return _actor(user)


def _new_user(email: str, display_name: str, passphrase: str, *, is_admin: bool) -> User:
    try:
        passphrase_hash = pw.hash_passphrase(passphrase)
    except pw.WeakPassphraseError as exc:
        raise InvalidInputError(str(exc), field_name="passphrase") from exc
    return User(
        id=uuid.uuid4(),
        email=_normalize_email(email),
        display_name=_clean_text(display_name, field_name="display_name", max_length=120),
        passphrase_hash=passphrase_hash,
        is_installation_admin=is_admin,
        is_active=True,
        failed_attempts=0,
        locked_until=None,
    )


def create_user(
    session: Session,
    actor: Actor,
    *,
    email: str,
    display_name: str,
    passphrase: str,
    is_installation_admin: bool = False,
) -> Actor:
    _require_admin(actor)
    user = _new_user(email, display_name, passphrase, is_admin=is_installation_admin)
    if session.scalar(select(User.id).where(User.email == user.email)):
        raise ConflictError("a user with this email already exists", field_name="email")
    session.add(user)
    session.flush()
    _audit(
        session,
        event="user.created",
        company_id=None,
        actor_id=actor.user_id,
        subject_id=user.id,
        detail={"is_installation_admin": is_installation_admin},
    )
    return _actor(user)


def list_users(session: Session, actor: Actor) -> list[Actor]:
    _require_admin(actor)
    users = session.scalars(select(User).order_by(User.display_name, User.id))
    return [_actor(user) for user in users]


# --- Authentication and sessions ----------------------------------------------


def authenticate(
    session: Session, *, email: str, passphrase: str, now: datetime | None = None
) -> AuthResult:
    moment = _now(now)
    try:
        normalized = _normalize_email(email)
    except InvalidInputError:
        pw.verify_passphrase(passphrase, pw.DUMMY_HASH)
        return AuthResult(status="invalid")
    user = session.scalar(select(User).where(User.email == normalized).with_for_update())
    if user is None or not user.is_active:
        pw.verify_passphrase(passphrase, pw.DUMMY_HASH)
        return AuthResult(status="invalid")
    if user.locked_until is not None and user.locked_until > moment:
        pw.verify_passphrase(passphrase, pw.DUMMY_HASH)
        return AuthResult(status="locked")
    if user.locked_until is not None:
        user.locked_until = None
        user.failed_attempts = 0

    if not pw.verify_passphrase(passphrase, user.passphrase_hash):
        user.failed_attempts += 1
        user.updated_at = moment
        if user.failed_attempts >= LOCK_THRESHOLD:
            user.locked_until = moment + LOCK_DURATION
            _audit(
                session,
                event="user.locked",
                company_id=None,
                actor_id=None,
                subject_id=user.id,
                detail={"locked_until": user.locked_until.isoformat()},
            )
            return AuthResult(status="locked")
        return AuthResult(status="invalid")

    user.failed_attempts = 0
    user.updated_at = moment
    token = secrets.token_urlsafe(32)
    expires_at = moment + SESSION_IDLE_TIMEOUT
    auth_session = AuthSession(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=_token_hash(token),
        created_at=moment,
        last_seen_at=moment,
        expires_at=expires_at,
        revoked_at=None,
    )
    session.add(auth_session)
    session.flush()
    _audit(session, event="session.created", company_id=None, actor_id=user.id)
    return AuthResult(
        status="ok", token=token, actor=_actor(user, auth_session.id), expires_at=expires_at
    )


def resolve_session(
    session: Session, token: str | None, now: datetime | None = None
) -> Actor | None:
    """Return the actor for a valid session token, sliding its idle expiry."""
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return None
    moment = _now(now)
    row = session.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.token_hash == _token_hash(token))
    ).first()
    if row is None:
        return None
    auth_session, user = row._tuple()
    if (
        auth_session.revoked_at is not None
        or auth_session.expires_at <= moment
        or auth_session.created_at + SESSION_ABSOLUTE_LIFETIME <= moment
        or not user.is_active
    ):
        return None
    if moment - auth_session.last_seen_at >= SESSION_TOUCH_INTERVAL:
        auth_session.last_seen_at = moment
        auth_session.expires_at = min(
            moment + SESSION_IDLE_TIMEOUT,
            auth_session.created_at + SESSION_ABSOLUTE_LIFETIME,
        )
    return _actor(user, auth_session.id)


def revoke_session(session: Session, actor: Actor, now: datetime | None = None) -> None:
    if actor.session_id is None:
        return
    auth_session = session.get(AuthSession, actor.session_id)
    if auth_session is not None and auth_session.revoked_at is None:
        auth_session.revoked_at = _now(now)
        _audit(session, event="session.revoked", company_id=None, actor_id=actor.user_id)


# --- Companies ----------------------------------------------------------------


def create_company(session: Session, actor: Actor, *, name: str, profile: str) -> CompanySummary:
    _require_admin(actor)
    organization_id = session.scalar(select(Organization.id))
    if organization_id is None:
        raise ConflictError("installation is not initialized")
    if profile not in PROFILES or (get_settings().production and profile != "commercial"):
        raise InvalidInputError("unsupported company profile", field_name="profile")
    company = Company(
        id=uuid.uuid4(),
        organization_id=organization_id,
        name=_clean_text(name, field_name="name", max_length=200),
        profile=profile,
        status="active",
        created_by=actor.user_id,
    )
    session.add(company)
    session.flush()
    set_company_scope(session, company.id)
    _initialize_profiles(session, company.id)
    _audit(
        session,
        event="company.created",
        company_id=company.id,
        actor_id=actor.user_id,
        detail={"name": company.name, "profile": profile},
    )
    return CompanySummary(company.id, company.name, company.profile, False)


def list_companies(session: Session, actor: Actor) -> list[CompanySummary]:
    """Companies for the switcher: active memberships, or every active company for admins."""
    rows = session.execute(
        text("SELECT company_id, name, profile FROM didban_user_companies(:user_id)"),
        {"user_id": actor.user_id},
    ).all()
    member_companies = {row.company_id for row in rows}
    if not actor.is_installation_admin:
        return [CompanySummary(r.company_id, r.name, r.profile, True) for r in rows]
    companies = session.scalars(
        select(Company).where(Company.status == "active").order_by(Company.name, Company.id)
    )
    return [CompanySummary(c.id, c.name, c.profile, c.id in member_companies) for c in companies]


def lock_current_membership(session: Session, access: CompanyAccess) -> CompanyAccess:
    # Access changes update the membership row under an update lock. Hold a
    # shared lock while reviewing and committing the currently allowed effect.
    user = session.get(
        User, access.actor.user_id, with_for_update={"read": True}, populate_existing=True
    )
    if user is None or not user.is_active:
        raise PermissionDeniedError("user is not active")
    if access.membership_id is None:
        raise PermissionDeniedError("this action requires company membership")
    session.get(
        Membership, access.membership_id, with_for_update={"read": True}, populate_existing=True
    )
    return load_access(session, access.actor, access.company_id)


def load_access(session: Session, actor: Actor, company_id: uuid.UUID) -> CompanyAccess:
    """Recheck current membership and permissions, and scope the transaction."""
    set_company_scope(session, company_id)
    company = session.get(Company, company_id)
    if company is None or company.status != "active":
        raise NotFoundError("company not found")
    membership = session.scalar(
        select(Membership).where(
            Membership.company_id == company_id,
            Membership.user_id == actor.user_id,
            Membership.is_active.is_(True),
        )
    )
    admin_extra = ADMIN_PERMISSIONS if actor.is_installation_admin else frozenset()
    if membership is None:
        if not actor.is_installation_admin:
            # Non-members cannot learn whether the company exists.
            raise NotFoundError("company not found")
        return CompanyAccess(
            company_id=company_id,
            actor=actor,
            membership_id=None,
            branch_scope="all",
            branch_ids=frozenset(),
            permissions=admin_extra,
            entity_permissions_configured=True,
        )
    branch_ids = session.scalars(
        select(MembershipBranch.branch_id).where(MembershipBranch.membership_id == membership.id)
    ).all()
    profiles, permissions = _member_permissions(session, membership)
    provenance = {}
    for permission in permissions:
        granted_by = [
            {"id": profile.id, "name": profile.name, "version": profile.version}
            for profile in profiles
            if list(permission) in profile.permissions
        ]
        provenance[permission] = {"source": "access_profile", "profiles": granted_by}
    return CompanyAccess(
        company_id=company_id,
        actor=actor,
        membership_id=membership.id,
        profile_ids=tuple(profile.id for profile in profiles),
        profile_names=tuple(profile.name for profile in profiles),
        branch_scope=membership.branch_scope,
        branch_ids=frozenset(branch_ids),
        permissions=permissions | admin_extra,
        permission_provenance=provenance,
        entity_permissions_configured=True,
    )


def authorize_user(
    session: Session, *, user_id: uuid.UUID, company_id: uuid.UUID, module: str, action: str
) -> CompanyAccess:
    """Recheck a user's current authority for background jobs and bot channels."""
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise PermissionDeniedError("user is not active")
    access = load_access(session, _actor(user), company_id)
    access.require(module, action)
    return access


# --- Branches -----------------------------------------------------------------


def list_branches(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view"
) -> list[Branch]:
    access.require("branches", permission)
    branches = session.scalars(
        select(Branch).where(Branch.company_id == access.company_id).order_by(Branch.code)
    ).all()
    return [b for b in branches if access.can_see_branch(b.id)]


def create_branch(session: Session, access: CompanyAccess, *, code: str, name: str) -> Branch:
    access.require("branches", "create")
    clean_code = _clean_text(code, field_name="code", max_length=20)
    if session.scalar(
        select(Branch.id).where(Branch.company_id == access.company_id, Branch.code == clean_code)
    ):
        raise InvalidInputError("branch code already exists", field_name="code")
    branch = Branch(
        id=uuid.uuid4(),
        company_id=access.company_id,
        code=clean_code,
        name=_clean_text(name, field_name="name", max_length=200),
        is_active=True,
        version=1,
    )
    session.add(branch)
    session.flush()
    _audit(
        session,
        event="branch.created",
        company_id=access.company_id,
        actor_id=access.actor.user_id,
        detail={"branch_id": str(branch.id), "code": branch.code, "name": branch.name},
    )
    return branch


def update_branch(
    session: Session,
    access: CompanyAccess,
    branch_id: uuid.UUID,
    *,
    version: int,
    name: str | None = None,
    is_active: bool | None = None,
    now: datetime | None = None,
) -> Branch:
    access.require("branches", "delete" if is_active is False else "edit")
    branch = session.scalar(
        select(Branch)
        .where(Branch.id == branch_id, Branch.company_id == access.company_id)
        .with_for_update()
    )
    if branch is None:
        raise NotFoundError("branch not found")
    if branch.version != version:
        raise ConflictError("branch was changed by someone else")
    before = {"name": branch.name, "is_active": branch.is_active}
    if name is not None:
        branch.name = _clean_text(name, field_name="name", max_length=200)
    if is_active is not None:
        branch.is_active = is_active
    after = {"name": branch.name, "is_active": branch.is_active}
    if after == before:
        return branch
    branch.version += 1
    branch.updated_at = _now(now)
    _audit(
        session,
        event="branch.updated",
        company_id=access.company_id,
        actor_id=access.actor.user_id,
        detail={"branch_id": str(branch.id), "before": before, "after": after},
    )
    return branch


# --- Members ------------------------------------------------------------------


def list_members(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view"
) -> list[MemberSummary]:
    access.require("members", permission)
    rows = session.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.company_id == access.company_id)
        .order_by(User.display_name, Membership.id)
    ).all()
    names_by_member: dict[uuid.UUID, list[str]] = {}
    profile_rows = session.execute(
        select(MembershipProfile.membership_id, AccessProfile.name)
        .join(
            AccessProfile,
            (AccessProfile.company_id == MembershipProfile.company_id)
            & (AccessProfile.id == MembershipProfile.profile_id),
        )
        .where(MembershipProfile.company_id == access.company_id)
        .order_by(MembershipProfile.membership_id, AccessProfile.id)
    )
    for membership_id, name in profile_rows:
        names_by_member.setdefault(membership_id, []).append(name)
    return [_summary(m, u, tuple(names_by_member.get(m.id, []))) for m, u in rows]


def _membership(
    session: Session, access: CompanyAccess, membership_id: uuid.UUID, *, lock: bool = False
) -> tuple[Membership, User]:
    query = (
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.id == membership_id, Membership.company_id == access.company_id)
    )
    if lock:
        query = query.with_for_update(of=Membership)
    row = session.execute(query).first()
    if row is None:
        raise NotFoundError("member not found")
    membership, user = row._tuple()
    return membership, user


def get_member(
    session: Session,
    access: CompanyAccess,
    membership_id: uuid.UUID,
    *,
    permission: Literal["view", "export"] = "view",
) -> MemberDetail:
    access.require("members", permission)
    membership, user = _membership(session, access, membership_id)
    return _detail(session, membership, user)


def _detail(session: Session, membership: Membership, user: User) -> MemberDetail:
    profiles, effective = _member_permissions(session, membership)
    defaults = {tuple(permission) for profile in profiles for permission in profile.permissions}
    entries = tuple(
        PermissionEntry(
            module=module,
            label=MODULE_LABELS[module],
            action=action,
            profile_grant=(module, action) in defaults,
            effective=(module, action) in effective,
            profile_names=tuple(
                profile.name for profile in profiles if [module, action] in profile.permissions
            ),
        )
        for module, actions in CATALOG.items()
        for action in sorted(actions)
    )
    branch_ids = tuple(
        session.scalars(
            select(MembershipBranch.branch_id)
            .where(MembershipBranch.membership_id == membership.id)
            .order_by(MembershipBranch.branch_id)
        )
    )
    return MemberDetail(
        member=_summary(membership, user, tuple(profile.name for profile in profiles)),
        branch_ids=branch_ids,
        permissions=entries,
        profile_ids=tuple(profile.id for profile in profiles),
    )


def _check_not_self(access: CompanyAccess, membership: Membership) -> None:
    if membership.user_id == access.actor.user_id:
        raise PermissionDeniedError("you cannot change your own access")


def _validated_branches(
    session: Session, access: CompanyAccess, scope: str, branch_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    if scope not in BRANCH_SCOPES:
        raise InvalidInputError("unsupported branch scope", field_name="branch_scope")
    if scope == "all":
        return []
    unique = sorted(set(branch_ids))
    if not unique:
        raise InvalidInputError("select at least one branch", field_name="branch_ids")
    found = set(
        session.scalars(
            select(Branch.id).where(
                Branch.company_id == access.company_id,
                Branch.id.in_(unique),
                Branch.is_active.is_(True),
            )
        )
    )
    if found != set(unique):
        raise InvalidInputError("unknown or inactive branch", field_name="branch_ids")
    return unique


def _replace_branches(
    session: Session, access: CompanyAccess, membership_id: uuid.UUID, branch_ids: list[uuid.UUID]
) -> None:
    session.execute(delete(MembershipBranch).where(MembershipBranch.membership_id == membership_id))
    for branch_id in branch_ids:
        session.add(
            MembershipBranch(
                company_id=access.company_id, membership_id=membership_id, branch_id=branch_id
            )
        )


def add_member(
    session: Session,
    access: CompanyAccess,
    *,
    email: str,
    branch_scope: str = "all",
    branch_ids: list[uuid.UUID] | None = None,
    profile_ids: list[str] | None = None,
) -> MemberDetail:
    access = _lock_access_changes(session, access)
    access.require("members", "create")
    user = session.scalar(select(User).where(User.email == _normalize_email(email)))
    if user is None or not user.is_active:
        raise InvalidInputError("no active user with this email", field_name="email")
    if session.scalar(
        select(Membership.id).where(
            Membership.company_id == access.company_id, Membership.user_id == user.id
        )
    ):
        raise ConflictError("this user is already a member", field_name="email")
    branches = _validated_branches(session, access, branch_scope, branch_ids or [])
    selected = _validated_profiles(session, profile_ids or [])
    _check_profile_grants(access, _profile_permissions(selected))
    membership = Membership(
        id=uuid.uuid4(),
        company_id=access.company_id,
        user_id=user.id,
        branch_scope=branch_scope,
        is_active=True,
        version=1,
    )
    session.add(membership)
    session.flush()
    _replace_branches(session, access, membership.id, branches)
    _replace_profile_assignments(session, membership, selected)
    session.flush()
    _audit(
        session,
        event="member.added",
        company_id=access.company_id,
        actor_id=access.actor.user_id,
        subject_id=user.id,
        detail={
            "branch_scope": branch_scope,
            "branch_ids": [str(b) for b in branches],
            "profile_ids": [profile.id for profile in selected],
            "profiles": _profile_references(selected),
        },
    )
    return _detail(session, membership, user)


def update_member(
    session: Session,
    access: CompanyAccess,
    membership_id: uuid.UUID,
    *,
    version: int,
    branch_scope: str | None = None,
    branch_ids: list[uuid.UUID] | None = None,
    is_active: bool | None = None,
    now: datetime | None = None,
) -> MemberDetail:
    access = _lock_access_changes(session, access)
    access.require("members", "delete" if is_active is False else "edit")
    membership, user = _membership(session, access, membership_id, lock=True)
    _check_not_self(access, membership)
    if membership.version != version:
        raise ConflictError("member was changed by someone else")
    current_branches = sorted(
        session.scalars(
            select(MembershipBranch.branch_id).where(
                MembershipBranch.membership_id == membership.id
            )
        )
    )
    before = {
        "branch_scope": membership.branch_scope,
        "branch_ids": [str(b) for b in current_branches],
        "is_active": membership.is_active,
    }
    if branch_scope is not None or branch_ids is not None:
        scope = branch_scope or membership.branch_scope
        ids = branch_ids if branch_ids is not None else current_branches
        branches = _validated_branches(session, access, scope, ids)
        membership.branch_scope = scope
        if branches != current_branches:
            _replace_branches(session, access, membership.id, branches)

    if is_active is not None:
        if is_active and not membership.is_active:
            _, grants = _member_permissions(session, membership)
            _check_profile_grants(access, grants)
        membership.is_active = is_active

    session.flush()
    after_branches = sorted(
        session.scalars(
            select(MembershipBranch.branch_id).where(
                MembershipBranch.membership_id == membership.id
            )
        )
    )
    after = {
        "branch_scope": membership.branch_scope,
        "branch_ids": [str(b) for b in after_branches],
        "is_active": membership.is_active,
    }
    if after != before:
        membership.version += 1
        membership.updated_at = _now(now)
        session.flush()
        _audit(
            session,
            event="member.updated",
            company_id=access.company_id,
            actor_id=access.actor.user_id,
            subject_id=user.id,
            detail={"before": before, "after": after},
        )
    return _detail(session, membership, user)


def _check_profile_grants(access: CompanyAccess, grants: Iterable[Permission]) -> None:
    for module, action in grants:
        if not access.actor.is_installation_admin and not access.can(module, action):
            raise PermissionDeniedError("you cannot grant a permission you do not hold")


# --- Access profiles -----------------------------------------------------------

_DEFAULT_PROFILE_NAMES = {
    "finance_manager": "مدیر مالی",
    "advisor": "مشاور مالی",
    "owner": "مالک",
    "viewer": "مشاهده‌گر",
}


def _initialize_profiles(session: Session, company_id: uuid.UUID) -> None:
    for profile_id, permissions in DEFAULT_ACCESSES.items():
        session.add(
            AccessProfile(
                company_id=company_id,
                id=profile_id,
                name=_DEFAULT_PROFILE_NAMES[profile_id],
                permissions=[list(permission) for permission in sorted(permissions)],
                version=1,
            )
        )


def _profile_ids(session: Session, membership: Membership) -> tuple[str, ...]:
    return tuple(
        session.scalars(
            select(MembershipProfile.profile_id)
            .where(
                MembershipProfile.membership_id == membership.id,
            )
            .order_by(MembershipProfile.profile_id)
        )
    )


def _profiles(session: Session, ids: tuple[str, ...]) -> list[AccessProfile]:
    return list(
        session.scalars(
            select(AccessProfile)
            .where(
                AccessProfile.id.in_(ids),
            )
            .order_by(AccessProfile.id)
        )
    )


def _profile_references(profiles: list[AccessProfile]) -> list[dict[str, Any]]:
    return [
        {"id": profile.id, "name": profile.name, "version": profile.version} for profile in profiles
    ]


def _profile_permissions(
    profiles: list[AccessProfile],
) -> frozenset[Permission]:
    granted = {
        (module, action)
        for profile in profiles
        for module, action in profile.permissions
        if is_supported(module, action)
    }
    if (PAYROLL_MODULE, "view") not in granted:
        granted = {
            permission
            for permission in granted
            if parent_module(permission[0]) != PAYROLL_MODULE or permission[0] == PAYROLL_MODULE
        }
    return frozenset(granted)


def _member_permissions(
    session: Session,
    membership: Membership,
) -> tuple[list[AccessProfile], frozenset[Permission]]:
    profiles = _profiles(session, _profile_ids(session, membership))
    return profiles, _profile_permissions(profiles)


def _lock_access_changes(session: Session, access: CompanyAccess) -> CompanyAccess:
    # Serialize profile and member changes in the same company.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"access:{access.company_id}"},
    )
    session.flush()
    session.expire_all()
    return load_access(session, access.actor, access.company_id)


def list_access_profiles(
    session: Session,
    access: CompanyAccess,
    *,
    permission: Literal["view", "export"] = "view",
) -> list[AccessProfile]:
    access.require("members", permission)
    return list(
        session.scalars(select(AccessProfile).order_by(AccessProfile.name, AccessProfile.id))
    )


def _validated_profiles(session: Session, profile_ids: list[str]) -> list[AccessProfile]:
    profiles = _profiles(session, tuple(sorted(set(profile_ids))))
    if {profile.id for profile in profiles} != set(profile_ids):
        raise InvalidInputError("unknown access profile", field_name="profile_ids")
    return profiles


def _replace_profile_assignments(
    session: Session,
    membership: Membership,
    profiles: list[AccessProfile],
) -> None:
    session.execute(
        delete(MembershipProfile).where(MembershipProfile.membership_id == membership.id)
    )
    for profile in profiles:
        session.add(
            MembershipProfile(
                company_id=membership.company_id,
                membership_id=membership.id,
                profile_id=profile.id,
            )
        )


def _validated_profile_permissions(permissions: list[Permission]) -> list[list[str]]:
    if any(not is_supported(module, action) for module, action in permissions):
        raise InvalidInputError("unsupported module or action", field_name="permissions")
    return [list(permission) for permission in sorted(set(permissions))]


def _check_permission_change(
    access: CompanyAccess,
    membership: Membership,
    before: frozenset[Permission],
    after: frozenset[Permission],
) -> None:
    if before == after:
        return
    _check_not_self(access, membership)
    _check_profile_grants(access, after - before)


def _check_profile_update(
    session: Session,
    access: CompanyAccess,
    profile: AccessProfile,
    grants: list[list[str]],
    name: str,
) -> None:
    added = {tuple(permission) for permission in grants} - {
        tuple(permission) for permission in profile.permissions
    }
    _check_profile_grants(access, added)
    affected = session.scalars(
        select(Membership).where(
            Membership.id.in_(
                select(MembershipProfile.membership_id).where(
                    MembershipProfile.profile_id == profile.id
                )
            ),
        )
    ).all()
    replacement = AccessProfile(
        company_id=access.company_id,
        id=profile.id,
        name=name,
        permissions=grants,
        version=profile.version + 1,
    )
    for membership in affected:
        profiles, old_effective = _member_permissions(session, membership)
        resulting = [replacement if item.id == profile.id else item for item in profiles]
        new_effective = _profile_permissions(resulting)
        _check_permission_change(access, membership, old_effective, new_effective)
        membership.version += 1
        membership.updated_at = _now(None)


def save_access_profile(
    session: Session,
    access: CompanyAccess,
    *,
    name: str,
    permissions: list[Permission],
    profile_id: str | None = None,
    version: int | None = None,
) -> AccessProfile:
    access = _lock_access_changes(session, access)
    access.require("members", "create" if profile_id is None else "edit")
    name = _clean_text(name, field_name="name", max_length=120)
    grants = _validated_profile_permissions(permissions)
    if session.scalar(
        select(AccessProfile.id).where(
            AccessProfile.name == name,
            AccessProfile.id != (profile_id or ""),
        )
    ):
        raise InvalidInputError("profile name already exists", field_name="name")
    if profile_id is None:
        _check_profile_grants(access, (tuple(grant) for grant in grants))
        profile = AccessProfile(
            company_id=access.company_id,
            id=str(uuid.uuid4()),
            name=name,
            permissions=grants,
            version=1,
        )
        session.add(profile)
        before = None
    else:
        profile = session.get(AccessProfile, (access.company_id, profile_id))
        if profile is None:
            raise NotFoundError("access profile not found")
        if profile.version != version:
            raise ConflictError("access profile was changed by someone else")
        before = {
            "name": profile.name,
            "permissions": profile.permissions,
            "version": profile.version,
        }
        if profile.name == name and profile.permissions == grants:
            return profile
        if profile.permissions != grants:
            _check_profile_update(session, access, profile, grants, name)
        profile.name = name
        profile.permissions = grants
        profile.version += 1
    session.flush()
    record_audit(
        session,
        access,
        event="access_profile.saved",
        detail={
            "profile_id": profile.id,
            "before": before,
            "after": {
                "name": profile.name,
                "permissions": profile.permissions,
                "version": profile.version,
            },
        },
    )
    return profile


def assign_access_profiles(
    session: Session,
    access: CompanyAccess,
    membership_id: uuid.UUID,
    *,
    version: int,
    profile_ids: list[str],
) -> MemberDetail:
    access = _lock_access_changes(session, access)
    access.require("members", "edit")
    membership, user = _membership(session, access, membership_id, lock=True)
    _check_not_self(access, membership)
    if membership.version != version:
        raise ConflictError("member was changed by someone else")
    if not membership.is_active:
        raise ConflictError("member is inactive")
    ids = tuple(sorted(set(profile_ids)))
    selected = _validated_profiles(session, profile_ids)
    old_profiles, before = _member_permissions(session, membership)
    if ids == _profile_ids(session, membership):
        return _detail(session, membership, user)
    after = _profile_permissions(selected)
    _check_permission_change(access, membership, before, after)
    _replace_profile_assignments(session, membership, selected)
    membership.version += 1
    membership.updated_at = _now(None)
    session.flush()
    _audit(
        session,
        event="member.profiles_changed",
        company_id=access.company_id,
        actor_id=access.actor.user_id,
        subject_id=user.id,
        detail={
            "before": [profile.id for profile in old_profiles],
            "after": list(ids),
            "before_profiles": _profile_references(old_profiles),
            "after_profiles": _profile_references(selected),
        },
    )
    return _detail(session, membership, user)


# --- Audit --------------------------------------------------------------------


def list_audit(
    session: Session,
    access: CompanyAccess,
    *,
    limit: int | None = 100,
    permission: Literal["view", "export"] = "view",
) -> list[AuditEntry]:
    access.require("members", permission)
    actor = aliased(User)
    subject = aliased(User)
    trade_kinds = [
        kind for kind, module in TRADE_ORDER_MODULES.items() if access.can(module, "view")
    ]
    visible_trade_event = AccessAuditEvent.detail["kind"].as_string().in_(trade_kinds)
    if access.branch_scope != "all":
        visible_trade_event &= (
            AccessAuditEvent.detail["branch_id"]
            .as_string()
            .in_(str(branch_id) for branch_id in access.branch_ids)
        )
    query = (
        select(AccessAuditEvent, actor.email, subject.email)
        .outerjoin(actor, actor.id == AccessAuditEvent.actor_user_id)
        .outerjoin(subject, subject.id == AccessAuditEvent.subject_user_id)
        .where(
            AccessAuditEvent.company_id == access.company_id,
            or_(AccessAuditEvent.event != TRADE_ORDER_DRAFT_CREATED, visible_trade_event),
        )
        .order_by(AccessAuditEvent.created_at.desc(), AccessAuditEvent.id.desc())
    )
    if limit is not None:
        query = query.limit(max(1, min(limit, 500)))
    return [
        AuditEntry(
            event_id=event.id,
            event=event.event,
            actor_email=actor_email,
            subject_email=subject_email,
            detail=event.detail,
            created_at=event.created_at,
        )
        for event, actor_email, subject_email in session.execute(query)
    ]
