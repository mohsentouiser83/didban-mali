"""Permission catalog and default company-access templates.

Posting, report approval, reconciliation and confidential payroll are independent
permissions granted through assigned accesses.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final, Literal

from didban.access.entities import ENTITY_ACTIONS, expand_legacy_permissions

DefaultAccess = Literal["finance_manager", "advisor", "owner", "viewer"]
Permission = tuple[str, str]


ACTIONS: Final[tuple[str, ...]] = (
    "view",
    "create",
    "edit",
    "delete",
    "import",
    "export",
    "approve",
    "post",
)

_CRUD: Final = frozenset({"view", "create", "edit", "delete"})
_DATA: Final = _CRUD | {"import", "export"}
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
    "tax": frozenset({"view", "create", "edit", "approve", "import", "export"}),
    "budgets": frozenset({"view", "create", "edit", "approve", "import"}),
    "purchasing": frozenset({"view", "create", "approve", "import"}),
    "sales": frozenset(
        {
            "view",
            "create",
            "approve",
            "approve_discount",
            "approve_commission",
            "import",
        }
    ),
    "inventory": _CRUD | {"approve", "import"},
    "settlements": frozenset({"view", "create", "edit", "import", "export", "approve"}),
    "reconciliation": frozenset({"view", "create", "edit", "import", "export", "approve"}),
    "treasury": frozenset({"view", "create", "edit", "import", "export", "approve"}),
    "fixed_assets": frozenset({"view", "create", "edit", "import", "export", "approve"}),
    "reports": frozenset({"view", "create", "edit", "delete", "export", "approve"}),
    "payroll": _DATA | {"approve", "post"},
    **dict.fromkeys(MASTER_DATA_MODULES, _DATA),
}

CATALOG: Final[Mapping[str, frozenset[str]]] = {**LEGACY_CATALOG, **ENTITY_ACTIONS}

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
        granted |= _only(module, "view", "create", "edit", "import", "export")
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
