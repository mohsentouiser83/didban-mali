"""Application services for identity, companies, branches, and memberships.

Every function receives a SQLAlchemy session inside a transaction owned by the
caller. Company-scoped functions set the PostgreSQL company scope before they
touch company-scoped tables, so row-level security backs up the service checks.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.orm import Session, aliased

from didban.access import passphrase as pw
from didban.access.permissions import (
    CATALOG,
    OWNER_GRANTED_REPORT_APPROVAL_ROLES,
    PAYROLL_MODULE,
    PRIVILEGED_ROLES,
    REPORT_APPROVAL,
    ROLE_DEFAULTS,
    TRADE_ORDER_DRAFT_CREATED,
    TRADE_ORDER_MODULES,
    Permission,
    Role,
    effective_permissions,
    is_role,
    is_supported,
)
from didban.persistence.database import set_company_scope
from didban.persistence.models import (
    AccessAuditEvent,
    AuthSession,
    Branch,
    Company,
    Membership,
    MembershipBranch,
    Organization,
    PermissionOverride,
    User,
)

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
ADMIN_PERMISSIONS: Final[frozenset[Permission]] = frozenset(
    (module, action)
    for module in ("members", "branches", "company_settings")
    for action in CATALOG[module]
    if action != "export"
)


# --- Errors -------------------------------------------------------------------


class AccessError(Exception):
    """Base class for access service failures.

    ``field_name`` names the request field the failure belongs to, if any.
    """

    def __init__(self, message: str, *, field_name: str | None = None) -> None:
        super().__init__(message)
        self.field_name = field_name


class NotFoundError(AccessError):
    pass


class PermissionDeniedError(AccessError):
    pass


class ConflictError(AccessError):
    pass


class InvalidInputError(AccessError):
    pass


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
    role: Role | None
    branch_scope: str
    branch_ids: frozenset[uuid.UUID]
    permissions: frozenset[Permission]

    def can(self, module: str, action: str) -> bool:
        return (module, action) in self.permissions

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
    role: Role | None


@dataclass(frozen=True)
class MemberSummary:
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    role: Role
    branch_scope: str
    is_active: bool
    version: int


@dataclass(frozen=True)
class PermissionEntry:
    module: str
    action: str
    role_default: bool
    override: str | None
    effective: bool


@dataclass(frozen=True)
class MemberDetail:
    member: MemberSummary
    branch_ids: tuple[uuid.UUID, ...]
    permissions: tuple[PermissionEntry, ...] = field(default_factory=tuple)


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


def _summary(membership: Membership, user: User) -> MemberSummary:
    return MemberSummary(
        membership_id=membership.id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=membership.role,  # type: ignore[arg-type]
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
    auth_session, user = row.tuple()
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
    if profile not in PROFILES:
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
    _audit(
        session,
        event="company.created",
        company_id=company.id,
        actor_id=actor.user_id,
        detail={"name": company.name, "profile": profile},
    )
    return CompanySummary(company.id, company.name, company.profile, None)


def list_companies(session: Session, actor: Actor) -> list[CompanySummary]:
    """Companies for the switcher: active memberships, or every active company for admins."""
    rows = session.execute(
        text("SELECT company_id, name, profile, role FROM didban_user_companies(:user_id)"),
        {"user_id": actor.user_id},
    ).all()
    roles: dict[uuid.UUID, Role] = {row.company_id: row.role for row in rows}
    if not actor.is_installation_admin:
        return [CompanySummary(r.company_id, r.name, r.profile, r.role) for r in rows]
    companies = session.scalars(
        select(Company).where(Company.status == "active").order_by(Company.name, Company.id)
    )
    return [CompanySummary(c.id, c.name, c.profile, roles.get(c.id)) for c in companies]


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
            role=None,
            branch_scope="all",
            branch_ids=frozenset(),
            permissions=admin_extra,
        )
    role: Role = membership.role  # type: ignore[assignment]
    overrides = session.execute(
        select(
            PermissionOverride.module, PermissionOverride.action, PermissionOverride.effect
        ).where(PermissionOverride.membership_id == membership.id)
    ).all()
    branch_ids = session.scalars(
        select(MembershipBranch.branch_id).where(MembershipBranch.membership_id == membership.id)
    ).all()
    permissions = effective_permissions(role, [(o.module, o.action, o.effect) for o in overrides])
    return CompanyAccess(
        company_id=company_id,
        actor=actor,
        membership_id=membership.id,
        role=role,
        branch_scope=membership.branch_scope,
        branch_ids=frozenset(branch_ids),
        permissions=permissions | admin_extra,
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
    return [_summary(m, u) for m, u in rows]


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
    membership, user = row.tuple()
    return membership, user


def get_member(
    session: Session, access: CompanyAccess, membership_id: uuid.UUID, *,
    permission: Literal["view", "export"] = "view",
) -> MemberDetail:
    access.require("members", permission)
    membership, user = _membership(session, access, membership_id)
    return _detail(session, membership, user)


def _detail(session: Session, membership: Membership, user: User) -> MemberDetail:
    role: Role = membership.role  # type: ignore[assignment]
    overrides = {
        (o.module, o.action): o.effect
        for o in session.scalars(
            select(PermissionOverride).where(PermissionOverride.membership_id == membership.id)
        )
    }
    effective = effective_permissions(
        role,
        [(m, a, e) for (m, a), e in overrides.items()],  # type: ignore[misc]
    )
    defaults = ROLE_DEFAULTS[role]
    entries = tuple(
        PermissionEntry(
            module=module,
            action=action,
            role_default=(module, action) in defaults,
            override=overrides.get((module, action)),
            effective=(module, action) in effective,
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
        member=_summary(membership, user), branch_ids=branch_ids, permissions=entries
    )


def _check_role_assignment(access: CompanyAccess, role: str) -> None:
    if role in PRIVILEGED_ROLES and not (
        access.actor.is_installation_admin or access.role == "owner"
    ):
        raise PermissionDeniedError("only the company owner can assign this role")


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
    role: str,
    branch_scope: str = "all",
    branch_ids: list[uuid.UUID] | None = None,
) -> MemberDetail:
    access.require("members", "create")
    if not is_role(role):
        raise InvalidInputError("unsupported role", field_name="role")
    _check_role_assignment(access, role)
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
    membership = Membership(
        id=uuid.uuid4(),
        company_id=access.company_id,
        user_id=user.id,
        role=role,
        branch_scope=branch_scope,
        is_active=True,
        version=1,
    )
    session.add(membership)
    session.flush()
    _replace_branches(session, access, membership.id, branches)
    session.flush()
    _audit(
        session,
        event="member.added",
        company_id=access.company_id,
        actor_id=access.actor.user_id,
        subject_id=user.id,
        detail={
            "role": role,
            "branch_scope": branch_scope,
            "branch_ids": [str(b) for b in branches],
        },
    )
    return _detail(session, membership, user)


def update_member(
    session: Session,
    access: CompanyAccess,
    membership_id: uuid.UUID,
    *,
    version: int,
    role: str | None = None,
    branch_scope: str | None = None,
    branch_ids: list[uuid.UUID] | None = None,
    is_active: bool | None = None,
    now: datetime | None = None,
) -> MemberDetail:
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
        "role": membership.role,
        "branch_scope": membership.branch_scope,
        "branch_ids": [str(b) for b in current_branches],
        "is_active": membership.is_active,
    }
    # Changing an owner or finance manager in any way needs the same authority as
    # assigning that role.
    _check_role_assignment(access, membership.role)

    if role is not None and role != membership.role:
        if not is_role(role):
            raise InvalidInputError("unsupported role", field_name="role")
        _check_role_assignment(access, role)
        if role == "viewer":
            session.execute(
                delete(PermissionOverride).where(
                    PermissionOverride.membership_id == membership.id,
                    PermissionOverride.module == PAYROLL_MODULE,
                    PermissionOverride.effect == "allow",
                )
            )
            session.flush()
        membership.role = role

    if branch_scope is not None or branch_ids is not None:
        scope = branch_scope or membership.branch_scope
        ids = branch_ids if branch_ids is not None else current_branches
        branches = _validated_branches(session, access, scope, ids)
        membership.branch_scope = scope
        if branches != current_branches:
            _replace_branches(session, access, membership.id, branches)

    if is_active is not None:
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
        "role": membership.role,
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


OverrideEffect = Literal["allow", "deny", "inherit"]


def _check_override_authority(
    access: CompanyAccess, target_role: str, module: str, action: str, effect: str
) -> None:
    if target_role == "viewer" and module == PAYROLL_MODULE and effect == "allow":
        raise InvalidInputError(
            "the viewer role cannot receive payroll access", field_name="effect"
        )
    _check_role_assignment(access, target_role)
    if (module, action) == REPORT_APPROVAL and target_role in OWNER_GRANTED_REPORT_APPROVAL_ROLES:
        if access.role != "owner":
            raise PermissionDeniedError(
                "only the current company owner grants or revokes report approval"
            )
        return
    # Members cannot grant authority they do not hold themselves.
    if effect == "allow" and not access.actor.is_installation_admin:
        if not access.can(module, action):
            raise PermissionDeniedError("you cannot grant a permission you do not hold")


def set_override(
    session: Session,
    access: CompanyAccess,
    membership_id: uuid.UUID,
    *,
    version: int,
    module: str,
    action: str,
    effect: str,
    now: datetime | None = None,
) -> MemberDetail:
    """Set one explicit member permission, or remove it with ``inherit``."""
    access.require("members", "edit")
    if not is_supported(module, action):
        raise InvalidInputError("unsupported module or action", field_name="action")
    if effect not in ("allow", "deny", "inherit"):
        raise InvalidInputError("unsupported effect", field_name="effect")
    membership, user = _membership(session, access, membership_id, lock=True)
    _check_not_self(access, membership)
    if membership.version != version:
        raise ConflictError("member was changed by someone else")
    if not membership.is_active:
        raise ConflictError("member is inactive")
    _check_override_authority(access, membership.role, module, action, effect)

    existing = session.get(PermissionOverride, (membership.id, module, action))
    before = existing.effect if existing else None
    after = None if effect == "inherit" else effect
    if before == after:
        return _detail(session, membership, user)

    moment = _now(now)
    if after is None:
        session.delete(existing)
    elif existing is None:
        session.add(
            PermissionOverride(
                company_id=access.company_id,
                membership_id=membership.id,
                module=module,
                action=action,
                effect=after,
                granted_by=access.actor.user_id,
                granted_at=moment,
            )
        )
    else:
        existing.effect = after
        existing.granted_by = access.actor.user_id
        existing.granted_at = moment
    membership.version += 1
    membership.updated_at = moment
    session.flush()
    _audit(
        session,
        event="member.permission_changed",
        company_id=access.company_id,
        actor_id=access.actor.user_id,
        subject_id=user.id,
        detail={
            "module": module,
            "action": action,
            "before": before,
            "after": after,
            "role": membership.role,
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
        visible_trade_event &= AccessAuditEvent.detail["branch_id"].as_string().in_(
            str(branch_id) for branch_id in access.branch_ids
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
            event_id=event.id, event=event.event, actor_email=actor_email,
            subject_email=subject_email, detail=event.detail, created_at=event.created_at,
        )
        for event, actor_email, subject_email in session.execute(query)
    ]
