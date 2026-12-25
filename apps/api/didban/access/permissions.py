"""Permission catalog and default company-access templates.

Posting, report approval, reconciliation and confidential payroll are independent
permissions granted through assigned accesses.
"""

# Persian business labels are intentional.
# ruff: noqa: RUF001
from __future__ import annotations

from collections.abc import Mapping
from typing import Final, Literal

from didban.access.entities import ENTITY_ACTIONS, ENTITY_LABELS, expand_legacy_permissions

DefaultAccess = Literal["finance_manager", "advisor", "owner", "viewer"]
Permission = tuple[str, str]


ACTIONS: Final[tuple[str, ...]] = (
    "view",
    "create",
    "edit",
    "delete",
    "export",
    "approve",
    "post",
)

_CRUD: Final = frozenset({"view", "create", "edit", "delete"})
_DATA: Final = _CRUD | {"export"}
MASTER_DATA_MODULES: Final = (
    "counterparties",
    "items",
    "warehouses",
    "bank_accounts",
    "cashboxes",
    "dimensions",
)
TRADE_ORDER_MODULES: Final = {"purchase": "purchasing", "sale": "sales"}
TRADE_ORDER_DRAFT_CREATED: Final = "trade_order.draft_created"

# Supported operations per module. Modules are added with their work packages.
LEGACY_CATALOG: Final[Mapping[str, frozenset[str]]] = {
    "members": _CRUD | {"export"},
    "branches": _CRUD | {"export"},
    "company_settings": frozenset({"view", "edit", "export"}),
    "chart_of_accounts": _DATA,
    "periods": frozenset({"view", "create", "edit", "approve", "export"}),
    "journals": _DATA | {"approve", "post"},
    "tax": frozenset({"view", "create", "edit", "approve", "export"}),
    "budgets": frozenset({"view", "create", "edit", "approve"}),
    "purchasing": frozenset({"view", "create", "approve"}),
    "sales": frozenset({"view", "create", "approve"}),
    "inventory": _CRUD | {"approve"},
    "settlements": frozenset({"view", "create", "edit", "export", "approve"}),
    "reconciliation": frozenset({"view", "create", "edit", "export", "approve"}),
    "treasury": frozenset({"view", "create", "edit", "export", "approve"}),
    "fixed_assets": frozenset({"view", "create", "edit", "export", "approve"}),
    "reports": frozenset({"view", "create", "edit", "delete", "export", "approve"}),
    "payroll": _DATA | {"approve", "post"},
    **dict.fromkeys(MASTER_DATA_MODULES, _DATA),
}

CATALOG: Final[Mapping[str, frozenset[str]]] = {**LEGACY_CATALOG, **ENTITY_ACTIONS}

MODULE_LABELS: Final = {
    "fixed_assets": "دارایی‌های ثابت",
    "budgets": "بودجه",
    "tax": "مالیات",
    "members": "اعضا و دسترسی",
    "branches": "شعبه‌ها",
    "company_settings": "تنظیمات شرکت",
    "chart_of_accounts": "سرفصل حساب‌ها",
    "periods": "دوره‌های مالی",
    "journals": "اسناد حسابداری",
    "purchasing": "خرید",
    "sales": "فروش",
    "inventory": "موجودی انبار",
    "settlements": "اسناد دریافت و پرداخت",
    "treasury": "عملیات بانکداری",
    "reconciliation": "مغایرت‌گیری",
    "reports": "گزارش‌ها",
    "payroll": "حقوق و دستمزد",
    "counterparties": "طرف‌های حساب",
    "items": "کالا‌ها",
    "warehouses": "انبار‌ها",
    "bank_accounts": "حساب‌های بانکی",
    "cashboxes": "صندوق‌ها",
    "dimensions": "ابعاد تحلیلی",
    **ENTITY_LABELS,
}
ACTION_LABELS: Final = {
    "view": "مشاهده",
    "create": "ایجاد",
    "edit": "ویرایش",
    "delete": "حذف",
    "export": "خروجی",
    "approve": "تأیید",
    "post": "ثبت قطعی",
}

PAYROLL_MODULE: Final = "payroll"


def _all(module: str) -> set[Permission]:
    return {(module, action) for action in CATALOG[module]}


def _only(module: str, *actions: str) -> set[Permission]:
    return {(module, action) for action in actions if action in CATALOG[module]}


def _finance_manager() -> frozenset[Permission]:
    granted: set[Permission] = set()
    for module in LEGACY_CATALOG:
        granted |= _all(module)
    return expand_legacy_permissions(granted)


def _advisor() -> frozenset[Permission]:
    granted: set[Permission] = set()
    for module in ("chart_of_accounts", "journals"):
        granted |= _only(module, "view", "create", "edit", "export")
    granted |= _all("reconciliation")
    granted |= _only("reports", "view", "create", "edit", "export")
    granted |= _only("periods", "view")
    granted |= _only("branches", "view")
    granted |= _only("company_settings", "view")
    granted |= _only("members", "view")
    for module in MASTER_DATA_MODULES:
        granted |= _only(module, "view")
    return expand_legacy_permissions(granted)


def _owner() -> frozenset[Permission]:
    granted: set[Permission] = set()
    for module in LEGACY_CATALOG:
        if module != PAYROLL_MODULE:
            granted |= _only(module, "view", "export")
    granted |= _all("members")
    granted |= _all("branches")
    granted |= _only("company_settings", "edit")
    return expand_legacy_permissions(granted)


def _viewer() -> frozenset[Permission]:
    return expand_legacy_permissions(
        (module, "view") for module in LEGACY_CATALOG if module != PAYROLL_MODULE
    )


DEFAULT_ACCESSES: Final[Mapping[DefaultAccess, frozenset[Permission]]] = {
    "finance_manager": _finance_manager(),
    "advisor": _advisor(),
    "owner": _owner(),
    "viewer": _viewer(),
}


def is_supported(module: str, action: str) -> bool:
    return action in CATALOG.get(module, frozenset())
