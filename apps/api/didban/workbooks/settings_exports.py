"""Export projections for the authorized company settings tables."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from typing import Final, Literal

from sqlalchemy.orm import Session

from didban.access import service as access_service
from didban.access.permissions import TRADE_ORDER_DRAFT_CREATED
from didban.access.service import Actor, AuditEntry, CompanyAccess
from didban.company import currencies
from didban.company import service as company_settings
from didban.errors import InvalidInputError
from didban.ledger import periods
from didban.workbooks.exports import ExportTable

Kind = Literal[
    "access-audit",
    "access-profiles",
    "branches",
    "currencies",
    "document-templates",
    "members",
    "member-permissions",
    "number-series",
    "periods",
    "period-history",
    "tax-units",
]
TITLES: Final[dict[Kind, str]] = {
    "access-audit": "سابقهٔ تغییر دسترسی",
    "access-profiles": "پروفایل‌های دسترسی",
    "branches": "شعب شرکت",
    "currencies": "ارز‌ها و منابع نرخ",  # noqa: RUF001
    "document-templates": "قالب اسناد",
    "members": "اعضای شرکت",
    "member-permissions": "مجوز‌های عضو",
    "number-series": "شماره‌گذاری اسناد",
    "periods": "دوره‌های مالی",
    "period-history": "تاریخچهٔ دورهٔ مالی",
    "tax-units": "واحد‌های مالیاتی شعبه",
}

_ROLES = {
    "finance_manager": "مدیر مالی",
    "advisor": "مشاور مالی",
    "owner": "مالک",
    "viewer": "مشاهده‌گر",
}
_BRANCH_SCOPE = {"all": "تمام شعب", "selected": "شعب انتخاب‌شده"}
_OVERRIDES = {"allow": "اجازهٔ فردی", "deny": "منع فردی"}
_PERIOD_ACTION = {"created": "ایجاد", "closed": "بستن", "reopened": "بازگشایی"}
_AUDIT_EVENTS = {
    "company.created": "ساخت شرکت",
    "branch.created": "ساخت شعبه",
    "branch.updated": "ویرایش شعبه",
    "member.added": "افزودن عضو",
    "member.updated": "تغییر عضویت",
    "member.permission_changed": "تغییر مجوز",
    "member.organizational_role_retired": "حذف نقش سازمانی از عضویت",
    "member.profiles_changed": "تخصیص دسترسی",
    "member.profiles_migrated": "انتقال دسترسی",
    "access_profile.saved": "ذخیرهٔ دسترسی",
    TRADE_ORDER_DRAFT_CREATED: "ایجاد پیش‌نویس سفارش",
}


def _label(labels: Mapping[str, str], value: object) -> str | None:
    return labels.get(value) if isinstance(value, str) else None


def _activity(active: bool) -> str:
    return "فعال" if active else "غیرفعال"


def _yes_no(value: bool) -> str:
    return "بله" if value else "خیر"


def installation_users(session: Session, actor: Actor) -> ExportTable:
    users = access_service.list_users(session, actor)
    return ExportTable(
        ("نام", "ایمیل", "سطح"),
        (
            (user.display_name, user.email, "مدیر نصب" if user.is_installation_admin else "کاربر")
            for user in users
        ),
    )


def _branches(session: Session, access: CompanyAccess) -> ExportTable:
    branches = access_service.list_branches(session, access, permission="export")
    return ExportTable(
        ("کد", "نام", "وضعیت"),
        ((branch.code, branch.name, _activity(branch.is_active)) for branch in branches),
    )


def _members(session: Session, access: CompanyAccess) -> ExportTable:
    members = access_service.list_members(session, access, permission="export")
    return ExportTable(
        ("نام", "ایمیل", "دسترسی", "دامنهٔ شعبه", "وضعیت"),
        (
            (
                member.display_name,
                member.email,
                "، ".join(member.profile_names),
                _BRANCH_SCOPE[member.branch_scope],
                _activity(member.is_active),
            )
            for member in members
        ),
    )


def _access_profiles(session: Session, access: CompanyAccess) -> ExportTable:
    profiles = access_service.list_access_profiles(session, access, permission="export")
    return ExportTable(
        ("نام دسترسی", "تعداد مجوزها"),
        ((profile.name, len(profile.permissions)) for profile in profiles),
    )


def _member_permissions(
    session: Session, access: CompanyAccess, membership_id: uuid.UUID
) -> ExportTable:
    member = access_service.get_member(session, access, membership_id, permission="export")
    return ExportTable(
        ("موجودیت", "عملیات", "مجوز دسترسی", "مجوز مؤثر", "منبع"),
        (
            (
                entry.module,
                entry.action,
                _yes_no(entry.profile_grant),
                _yes_no(entry.effective),
                "، ".join(entry.profile_names) or "بدون مجوز",
            )
            for entry in member.permissions
        ),
        basis=(
            ("نام عضو", member.member.display_name),
            ("ایمیل", member.member.email),
            ("نسخهٔ عضویت", member.member.version),
        ),
    )


def _membership_state(detail: Mapping[str, object]) -> str:
    active = detail.get("is_active")
    name = detail.get("name")
    fields = (
        _label(_ROLES, detail.get("role")),
        _label(_BRANCH_SCOPE, detail.get("branch_scope")),
        _activity(active) if isinstance(active, bool) else None,
        name if isinstance(name, str) else None,
    )
    return "، ".join(field for field in fields if field)


def _changed_state(detail: Mapping[str, object]) -> str | None:
    before, after = detail.get("before"), detail.get("after")
    if not isinstance(before, dict) or not isinstance(after, dict):
        return None
    previous, current = _membership_state(before), _membership_state(after)
    changes = [f"از {previous} به {current}"] if previous != current else []
    old_branches, new_branches = before.get("branch_ids"), after.get("branch_ids")
    if isinstance(old_branches, list) and isinstance(new_branches, list):
        if len(old_branches) != len(new_branches):
            changes.append(f"تعداد شعب مجاز از {len(old_branches)} به {len(new_branches)} رسید")
        elif old_branches != new_branches:
            changes.append("شعب مجاز تغییر کرد")
    return "، ".join(changes) or None


def _audit_summary(event: AuditEntry) -> str | None:
    """Include displayable changes only. Other event payload fields stay private."""
    detail = event.detail
    if event.event in {"company.created", "branch.created"}:
        name = detail.get("name")
        return name if isinstance(name, str) else None
    if event.event == "member.added":
        parts = (_membership_state(detail), _profile_audit_summary(event))
        return "، ".join(part for part in parts if part)
    if event.event == "member.permission_changed":
        if isinstance(detail.get("module"), str) and isinstance(detail.get("action"), str):
            previous = _label(_OVERRIDES, detail.get("before")) or "پیش‌فرض نقش"
            current = _label(_OVERRIDES, detail.get("after")) or "پیش‌فرض نقش"
            return f"{detail['module']}.{detail['action']} از {previous} به {current}"
    if event.event in {"branch.updated", "member.updated"}:
        return _changed_state(detail)
    if event.event == TRADE_ORDER_DRAFT_CREATED:
        kind = _label({"purchase": "خرید", "sale": "فروش"}, detail.get("kind"))
        version = detail.get("version")
        if kind is not None and isinstance(version, int):
            return f"{kind}، نسخهٔ {version}"
    return _profile_audit_summary(event)


def _profile_audit_summary(event: AuditEntry) -> str | None:
    detail = event.detail
    if event.event == "access_profile.saved":
        after = detail.get("after")
        if isinstance(after, dict) and isinstance(after.get("permissions"), list):
            return f"{after.get('name')}، {len(after['permissions'])} مجوز"
    if event.event in {"member.profiles_changed", "member.added"}:
        key = "after_profiles" if event.event == "member.profiles_changed" else "profiles"
        profiles = detail.get(key)
        if isinstance(profiles, list):
            return "، ".join(
                profile["name"] for profile in profiles
                if isinstance(profile, dict) and isinstance(profile.get("name"), str)
            ) or "بدون دسترسی"
    if event.event == "member.organizational_role_retired":
        return _label(_ROLES, detail.get("legacy_role"))
    if event.event == "member.profiles_migrated":
        return "انتقال مجوزهای قبلی"
    return None


def _audit(session: Session, access: CompanyAccess) -> ExportTable:
    events = access_service.list_audit(session, access, limit=None, permission="export")
    return ExportTable(
        ("زمان ثبت", "رویداد", "انجام‌دهنده", "عضو", "تغییر"),
        (
            (
                event.created_at,
                _AUDIT_EVENTS.get(event.event, event.event),
                event.actor_email or "سامانه",
                event.subject_email,
                _audit_summary(event),
            )
            for event in events
        ),
    )


def _periods(session: Session, access: CompanyAccess) -> ExportTable:
    rows = periods.period_rows(session, access, permission="export")
    return ExportTable(
        ("سال مالی", "وضعیت", "آغاز دوره (میلادی)", "پایان دوره (میلادی)"),
        (
            (
                period.fiscal_year,
                "بسته" if period.is_closed else "باز",
                period.start_date,
                period.end_date,
            )
            for period in rows
        ),
    )


def _period_history(session: Session, access: CompanyAccess, year: int) -> ExportTable:
    events = periods.history(session, access, year=year, permission="export")
    return ExportTable(
        ("زمان ثبت", "عملیات", "انجام‌دهنده", "دلیل", "نسخهٔ دوره"),
        (
            (
                event.created_at,
                _PERIOD_ACTION[event.action],
                event.actor_name,
                event.reason,
                event.version,
            )
            for event in events
        ),
        basis=(("سال مالی", year),),
    )


def _number_series(session: Session, access: CompanyAccess, year: int) -> ExportTable:
    series = company_settings.list_series(session, access, year, permission="export")
    return ExportTable(
        ("نوع سند", "شمارهٔ بعدی", "آخرین شمارهٔ صادر‌شده", "وضعیت"),
        (
            (
                item.label,
                item.example,
                item.last_number or None,
                "قفل" if item.locked else "قابل تغییر",
            )
            for item in series if item.configured
        ),
        basis=(("سال مالی", year),),
    )


def _templates(session: Session, access: CompanyAccess) -> ExportTable:
    templates = company_settings.list_templates(session, access, permission="export")
    return ExportTable(
        ("نوع سند", "عنوان چاپی", "لوگو", "هویت مالیاتی", "پانویس"),
        (
            (
                item.label,
                item.title,
                _yes_no(item.show_logo),
                _yes_no(item.show_tax_identity),
                item.footer,
            )
            for item in templates
        ),
    )


def _tax_units(session: Session, access: CompanyAccess) -> ExportTable:
    units = company_settings.list_tax_units_with_branches(session, access, permission="export")
    return ExportTable(
        ("شعبه", "کد شعبه", "کد شعبهٔ مالیاتی", "کد پستی", "نشانی"),
        (
            (branch.name, branch.code, unit.tax_branch_code, unit.postal_code, unit.address)
            for unit, branch in units
        ),
    )


def _currencies(session: Session, access: CompanyAccess) -> ExportTable:
    values = currencies.list_currencies(session, access, permission="export")
    return ExportTable(
        ("کد", "نام ارز", "منبع پیش‌فرض نرخ"),
        ((item.code, item.name, item.default_rate_source or "ارز مبنا") for item in values),
    )


_STATIC: Final[dict[Kind, Callable[[Session, CompanyAccess], ExportTable]]] = {
    "access-audit": _audit,
    "access-profiles": _access_profiles,
    "branches": _branches,
    "currencies": _currencies,
    "document-templates": _templates,
    "members": _members,
    "periods": _periods,
    "tax-units": _tax_units,
}


def table_for(
    session: Session,
    access: CompanyAccess,
    kind: Kind,
    *,
    fiscal_year: int | None,
    membership_id: uuid.UUID | None,
) -> ExportTable:
    if kind == "member-permissions":
        if membership_id is None:
            raise InvalidInputError("a membership is required", field_name="membership_id")
        return _member_permissions(session, access, membership_id)
    if kind in {"number-series", "period-history"}:
        if fiscal_year is None:
            raise InvalidInputError("a fiscal year is required", field_name="fiscal_year")
        builder = _number_series if kind == "number-series" else _period_history
        return builder(session, access, fiscal_year)
    return _STATIC[kind](session, access)
