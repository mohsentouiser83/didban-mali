import secrets
from datetime import timedelta, timezone
from hashlib import sha256

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .errors import require
from .models import LoginAttempt, LoginSession, Membership, User, now
from .module_access import Action, Module

hasher = PasswordHasher()
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(32))


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def authenticate(db: Session, token: str | None) -> tuple[User, LoginSession]:
    require(bool(token), "authentication_required", "دوباره وارد شوید.", 401)
    session = db.scalar(select(LoginSession).where(LoginSession.token_hash == digest(token or "")))
    require(session is not None, "session_expired", "دوباره وارد شوید.", 401)
    assert session
    require(
        session.expires_at.replace(tzinfo=timezone.utc) > now(), "session_expired", "دوباره وارد شوید.", 401
    )
    user = db.get(User, session.user_id)
    require(user is not None and user.active, "access_revoked", "دسترسی حساب غیرفعال است.", 401)
    assert user
    return user, session


def may_manage_accounts(member: Membership) -> bool:
    return member.role in ("owner", "finance_manager")


def module_override(member: Membership, scope: tuple[Module, Action]) -> bool | None:
    module, action = scope
    return (member.module_access or {}).get(module, {}).get(action)


def role_module_override(db: Session, member: Membership, scope: tuple[Module, Action]) -> bool | None:
    direct = module_override(member, scope)
    if direct is not None:
        return direct
    if not member.role_id:
        return None
    from .models import CustomRole

    module, action = scope
    access = db.scalar(
        select(CustomRole.module_access).where(
            CustomRole.company_id == member.company_id,
            CustomRole.id == member.role_id,
            CustomRole.active.is_(True),
        )
    )
    return (access or {}).get(module, {}).get(action)


def has_request_write_grant(db: Session, company: str, user: User) -> bool:
    return db.info.get("authorized_module_write") == (company, user.id)


def membership(
    db: Session,
    company: str,
    user: User,
    operation: str = "read",
    *,
    scope: tuple[Module, Action] | None = None,
) -> Membership:
    member = db.scalar(
        select(Membership).where(
            Membership.company_id == company, Membership.user_id == user.id, Membership.active.is_(True)
        )
    )
    require(member is not None, "not_found", "شرکت پیدا نشد.", 404)
    assert member
    override = role_module_override(db, member, scope) if scope is not None else None
    require(override is not False, "module_access_denied", "مجوز این عملیات را ندارید.", 403)
    if operation in ("write", "manage_accounts") and (
        override is True or (scope is None and has_request_write_grant(db, company, user))
    ):
        return member
    if operation == "owner":
        require(member.role == "owner", "permission_denied", "فقط مالک شرکت مجاز است.", 403)
    elif operation == "manage_accounts":
        require(may_manage_accounts(member), "permission_denied", "مجوز مدیریت حساب‌ها را ندارید.", 403)
    elif operation == "write":
        require(
            member.role in ("owner", "finance_manager", "advisor")
            or role_module_override(db, member, ("accounting", "create")) is True,
            "permission_denied",
            "اجازه ثبت ندارید.",
            403,
        )
    elif operation == "approve":
        require(
            member.role == "finance_manager"
            or (member.role in ("owner", "advisor") and member.approve_financial_report),
            "permission_denied",
            "مجوز تأیید گزارش ندارید.",
            403,
        )
    return member


def require_payroll_access(db: Session, company: str, user: User, *, write: bool = False) -> Membership:
    """Enforce company-scoped confidentiality guard (D36) for payroll and employee endpoints."""
    member = membership(db, company, user, "write" if write else "read")
    view_override = role_module_override(db, member, ("payroll", "view"))
    require(view_override is not False, "module_access_denied", "مجوز این عملیات را ندارید.", 403)
    if write and has_request_write_grant(db, company, user):
        return member
    if not write and view_override is True:
        return member
    if member.role == "finance_manager":
        return member
    from .accounting_models import AccountingPermission

    permission = db.scalar(
        select(AccountingPermission).where(
            AccountingPermission.company_id == company,
            AccountingPermission.membership_id == member.id,
        )
    )
    allowed = member.role in ("owner", "advisor") and bool(permission and permission.view_payroll)
    require(
        allowed,
        "payroll_access_required",
        "مجوز مشاهده یا مدیریت اطلاعات حقوق و دستمزد را ندارید.",
        403,
    )
    return member


def require_payroll_rate_management(db: Session, company: str, user: User) -> Membership:
    """Enforce independent company-scoped permission for creating, editing, or verifying payroll rate sets."""
    member = membership(db, company, user, "read")
    if member.role == "finance_manager":
        return member
    from .accounting_models import AccountingPermission

    permission = db.scalar(
        select(AccountingPermission).where(
            AccountingPermission.company_id == company,
            AccountingPermission.membership_id == member.id,
        )
    )
    allowed = member.role in ("owner", "advisor") and bool(permission and permission.manage_payroll_rates)
    require(
        allowed,
        "payroll_rate_permission_required",
        "مجوز مستقل مدیریت و تأیید نرخ‌های حقوق را ندارید.",
        403,
    )
    return member


def login(db: Session, email: str, password: str, ip: str) -> tuple[dict, str | None]:
    fingerprint = digest(email.strip().lower() + "|" + ip)
    count = (
        db.scalar(
            select(func.count())
            .select_from(LoginAttempt)
            .where(
                LoginAttempt.fingerprint == fingerprint,
                LoginAttempt.created_at > now() - timedelta(minutes=15),
                LoginAttempt.succeeded.is_(False),
            )
        )
        or 0
    )
    require(count < 8, "login_rate_limited", "۱۵ دقیقه دیگر تلاش کنید.", 429)
    user = db.scalar(select(User).where(User.email == email.strip().lower(), User.active.is_(True)))
    valid = False
    try:
        valid = hasher.verify(user.password_hash if user else DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError):
        pass
    db.add(LoginAttempt(fingerprint=fingerprint, succeeded=bool(user and valid)))
    if not user or not valid:
        return {"error": "ایمیل یا رمز عبور درست نیست."}, None
    token = secrets.token_urlsafe(48)
    session = LoginSession(
        user_id=user.id,
        token_hash=digest(token),
        csrf=secrets.token_urlsafe(32),
        expires_at=now() + timedelta(hours=settings.session_hours),
    )
    db.add(session)
    db.flush()
    return {"user": public_user(user), "csrf": session.csrf}, token


def public_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "installation_admin": user.installation_admin,
        "avatar": getattr(user, "avatar", None),
    }
