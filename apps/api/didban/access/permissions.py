"""Permission catalog, role defaults, and effective-permission resolution.

An explicit member override takes precedence over the role default. Financial
authorities (posting, report approval, reconciliation, confidential payroll)
are separate permissions, and ownership alone grants none of them.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Final, Literal

Role = Literal["finance_manager", "advisor", "owner", "viewer"]
Effect = Literal["allow", "deny"]
Permission = tuple[str, str]

ROLES: Final[tuple[Role, ...]] = ("finance_manager", "advisor", "owner", "viewer")
EFFECTS: Final[tuple[Effect, ...]] = ("allow", "deny")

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
CATALOG: Final[Mapping[str, frozenset[str]]] = {
    "members": _CRUD | {"export"},
    "branches": _CRUD | {"export"},
    "company_settings": frozenset({"view", "edit", "export"}),
    "chart_of_accounts": _DATA,
    "periods": frozenset({"view", "create", "edit", "approve", "export"}),
    "journals": _DATA | {"approve", "post"},
    "tax": frozenset({"view", "create", "edit", "approve", "import", "export"}),
    "budgets": frozenset({"view", "create", "edit", "approve", "import"}),
    "purchasing": frozenset({"view", "create", "approve", "import"}),
    "sales": frozenset({
        "view", "create", "approve", "approve_discount", "approve_commission", "import",
    }),
    "inventory": _CRUD | {"approve", "import"},
    "settlements": frozenset({"view", "create", "edit", "import", "export", "approve"}),
    "reconciliation": frozenset({"view", "create", "edit", "import", "export", "approve"}),
    "treasury": frozenset({"view", "create", "edit", "import", "export", "approve"}),
    "fixed_assets": frozenset({"view", "create", "edit", "import", "export", "approve"}),
    "reports": frozenset({"view", "create", "edit", "delete", "export", "approve"}),
    "payroll": _DATA | {"approve", "post"},
    **dict.fromkeys(MASTER_DATA_MODULES, _DATA),
}

REPORT_APPROVAL: Final[Permission] = ("reports", "approve")
PAYROLL_MODULE: Final = "payroll"


def _all(module: str) -> set[Permission]:
    return {(module, action) for action in CATALOG[module]}


def _only(module: str, *actions: str) -> set[Permission]:
    return {(module, action) for action in actions if action in CATALOG[module]}


def _finance_manager() -> frozenset[Permission]:
    granted: set[Permission] = set()
    for module in CATALOG:
        granted |= _all(module)
    return frozenset(granted)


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
    return frozenset(granted)


def _owner() -> frozenset[Permission]:
    granted: set[Permission] = set()
    for module in CATALOG:
        if module != PAYROLL_MODULE:
            granted |= _only(module, "view", "export")
    granted |= _all("members")
    granted |= _all("branches")
    granted |= _only("company_settings", "edit")
    return frozenset(granted)


def _viewer() -> frozenset[Permission]:
    return frozenset((module, "view") for module in CATALOG if module != PAYROLL_MODULE)


ROLE_DEFAULTS: Final[Mapping[Role, frozenset[Permission]]] = {
    "finance_manager": _finance_manager(),
    "advisor": _advisor(),
    "owner": _owner(),
    "viewer": _viewer(),
}

# Only the current owner grants or revokes report approval for these roles.
OWNER_GRANTED_REPORT_APPROVAL_ROLES: Final[frozenset[Role]] = frozenset({"owner", "advisor"})
# Assigning or changing these roles requires the company owner or an installation admin.
PRIVILEGED_ROLES: Final[frozenset[Role]] = frozenset({"owner", "finance_manager"})


def is_supported(module: str, action: str) -> bool:
    return action in CATALOG.get(module, frozenset())


def is_role(value: str) -> bool:
    return value in ROLES


def effective_permissions(
    role: Role, overrides: Iterable[tuple[str, str, Effect]]
) -> frozenset[Permission]:
    """Apply explicit overrides to the role defaults.

    The viewer role never receives payroll access, whatever the overrides say.
    """
    granted = set(ROLE_DEFAULTS[role])
    for module, action, effect in overrides:
        if not is_supported(module, action):
            continue
        if effect == "allow":
            granted.add((module, action))
        else:
            granted.discard((module, action))
    if role == "viewer":
        granted = {perm for perm in granted if perm[0] != PAYROLL_MODULE}
    return frozenset(granted)
