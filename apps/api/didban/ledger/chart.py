"""Chart of accounts (D25).

A company's chart starts once from an approved template. The template code and
version are recorded with the chart, so the starting point stays traceable.
The chart, its accounts, and its operating roles are created in the caller's
transaction; a concurrent second attempt finds the recorded chart and fails.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Final

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from didban.access.service import (
    CompanyAccess,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    record_audit,
)
from didban.persistence.models import ChartAccount, ChartAccountRole, CompanyChart

TEMPLATES_DIR: Final = Path(__file__).parent / "templates"
LEVELS: Final = ("group", "general", "subsidiary")
DETAIL_TYPES: Final = frozenset({"counterparty", "bank_account", "cash_box", "employee"})
BALANCES: Final = frozenset({"debit", "credit", "either"})
_CODE_LENGTH: Final = {"group": 1, "general": 3, "subsidiary": 5}


@dataclass(frozen=True)
class DetailPosition:
    type: str
    required: bool


@dataclass(frozen=True)
class TemplateAccount:
    level: str
    code: str
    title: str
    normal_balance: str | None = None
    role: str | None = None
    detail1: DetailPosition | None = None
    detail2: DetailPosition | None = None


@dataclass(frozen=True)
class ChartTemplate:
    code: str
    version: int
    title: str
    accounts: tuple[TemplateAccount, ...]


def _detail(raw: dict[str, Any] | None) -> DetailPosition | None:
    if raw is None:
        return None
    return DetailPosition(type=str(raw["type"]), required=bool(raw["required"]))


def _parent_code(level: str, code: str) -> str | None:
    if level == "group":
        return None
    return code[: _CODE_LENGTH[level] - 2]


def _validate_subsidiary(account: TemplateAccount, roles: set[str]) -> None:
    if account.normal_balance not in BALANCES:
        raise ValueError(f"invalid normal balance for {account.code}")
    if account.detail2 is not None and account.detail1 is None:
        raise ValueError(f"second detail without first for {account.code}")
    details = [d for d in (account.detail1, account.detail2) if d is not None]
    if any(d.type not in DETAIL_TYPES for d in details):
        raise ValueError(f"unknown detail type for {account.code}")
    if len({d.type for d in details}) != len(details):
        raise ValueError(f"detail types must differ for {account.code}")
    if account.role is not None:
        if account.role in roles:
            raise ValueError(f"duplicate role {account.role}")
        roles.add(account.role)


def validate_template(template: ChartTemplate) -> None:
    """Check a template against D25 before it is offered to any company."""
    codes: dict[str, str] = {}
    roles: set[str] = set()
    for account in template.accounts:
        if account.level not in LEVELS:
            raise ValueError(f"unknown level for {account.code}")
        if len(account.code) != _CODE_LENGTH[account.level] or not account.code.isdigit():
            raise ValueError(f"invalid code {account.code}")
        if account.code in codes:
            raise ValueError(f"duplicate code {account.code}")
        parent = _parent_code(account.level, account.code)
        if parent is not None:
            expected = LEVELS[LEVELS.index(account.level) - 1]
            if codes.get(parent) != expected:
                raise ValueError(f"missing parent for {account.code}")
        if account.level == "subsidiary":
            _validate_subsidiary(account, roles)
        elif account.normal_balance or account.role or account.detail1 or account.detail2:
            raise ValueError(f"only subsidiary accounts carry posting fields: {account.code}")
        codes[account.code] = account.level


@cache
def load_template(code: str) -> ChartTemplate:
    """Load an approved chart template by code."""
    if not code.isidentifier():
        raise NotFoundError("chart template not found")
    path = TEMPLATES_DIR / f"{code}.json"
    if not path.is_file():
        raise NotFoundError("chart template not found")
    raw = json.loads(path.read_text("utf-8"))
    template = ChartTemplate(
        code=str(raw["code"]),
        version=int(raw["version"]),
        title=str(raw["title"]),
        accounts=tuple(
            TemplateAccount(
                level=str(item["level"]),
                code=str(item["code"]),
                title=str(item["title"]),
                normal_balance=item.get("normal_balance"),
                role=item.get("role"),
                detail1=_detail(item.get("detail1")),
                detail2=_detail(item.get("detail2")),
            )
            for item in raw["accounts"]
        ),
    )
    if template.code != code:
        raise ValueError("template code does not match its file")
    validate_template(template)
    return template


def company_chart(session: Session, access: CompanyAccess) -> CompanyChart | None:
    access.require("chart_of_accounts", "view")
    return session.get(CompanyChart, access.company_id)


def create_chart_from_template(
    session: Session, access: CompanyAccess, *, template_code: str
) -> CompanyChart:
    """Create the company's chart once from an approved template."""
    access.require("chart_of_accounts", "create")
    template = load_template(template_code)
    inserted = session.execute(
        text(
            "INSERT INTO company_charts (company_id, template_code, template_version, created_by)"
            " VALUES (:company_id, :code, :version, :actor)"
            " ON CONFLICT (company_id) DO NOTHING RETURNING company_id"
        ),
        {
            "company_id": access.company_id,
            "code": template.code,
            "version": template.version,
            "actor": access.actor.user_id,
        },
    ).scalar()
    if inserted is None:
        raise ConflictError("the company already has a chart of accounts")
    ids: dict[str, uuid.UUID] = {}
    for item in template.accounts:
        account_id = uuid.uuid4()
        parent = _parent_code(item.level, item.code)
        session.add(
            ChartAccount(
                id=account_id,
                company_id=access.company_id,
                level=item.level,
                code=item.code,
                parent_id=ids[parent] if parent is not None else None,
                title=item.title,
                normal_balance=item.normal_balance,
                detail1_type=item.detail1.type if item.detail1 else None,
                detail1_required=bool(item.detail1 and item.detail1.required),
                detail2_type=item.detail2.type if item.detail2 else None,
                detail2_required=bool(item.detail2 and item.detail2.required),
                updated_by=access.actor.user_id,
            )
        )
        # Parents are flushed before children so the database checks each code.
        session.flush()
        ids[item.code] = account_id
    for item in template.accounts:
        if item.role is not None:
            session.add(
                ChartAccountRole(
                    company_id=access.company_id,
                    role=item.role,
                    account_id=ids[item.code],
                    updated_by=access.actor.user_id,
                )
            )
    session.flush()
    record_audit(
        session,
        access,
        event="chart_of_accounts.created",
        detail={
            "template": template.code,
            "template_version": template.version,
            "accounts": len(template.accounts),
        },
    )
    chart = session.get(CompanyChart, access.company_id)
    if chart is None:
        raise RuntimeError("chart was not recorded")
    return chart


def list_accounts(session: Session, access: CompanyAccess) -> list[ChartAccount]:
    access.require("chart_of_accounts", "view")
    return list(
        session.scalars(
            select(ChartAccount)
            .where(ChartAccount.company_id == access.company_id)
            .order_by(ChartAccount.code)
        )
    )


def list_roles(session: Session, access: CompanyAccess) -> list[ChartAccountRole]:
    access.require("chart_of_accounts", "view")
    return list(
        session.scalars(
            select(ChartAccountRole)
            .where(ChartAccountRole.company_id == access.company_id)
            .order_by(ChartAccountRole.role)
        )
    )


def set_role_account(
    session: Session,
    access: CompanyAccess,
    *,
    role: str,
    account_id: uuid.UUID,
    version: int,
) -> ChartAccountRole:
    """Map an operating role to another active subsidiary account."""
    access.require("chart_of_accounts", "edit")
    mapping = session.get(
        ChartAccountRole,
        (access.company_id, role),
        with_for_update=True,
        populate_existing=True,
    )
    if mapping is None:
        raise NotFoundError("operating role not found")
    if mapping.version != version:
        raise ConflictError("the role was changed by someone else")
    account = session.get(ChartAccount, account_id)
    if account is None or account.company_id != access.company_id:
        raise InvalidInputError("account not found", field_name="account_id")
    if account.level != "subsidiary" or not account.is_active:
        raise InvalidInputError(
            "an operating role needs an active subsidiary account", field_name="account_id"
        )
    if mapping.account_id == account.id:
        return mapping
    previous = mapping.account_id
    mapping.account_id = account.id
    mapping.version += 1
    mapping.updated_by = access.actor.user_id
    mapping.updated_at = func.now()  # type: ignore[assignment]
    session.flush()
    session.refresh(mapping)
    record_audit(
        session,
        access,
        event="chart_of_accounts.role_changed",
        detail={
            "role": role,
            "version": mapping.version,
            "from": str(previous),
            "to": str(account.id),
        },
    )
    return mapping
