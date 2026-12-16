"""Company chart setup, classification, and operating account mappings (D25)."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any, Final, Literal

from sqlalchemy import Select, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.persistence.models import ChartAccount, ChartAccountRole, Company, CompanyChart

TEMPLATES_DIR: Final = Path(__file__).parent / "templates"
LEVELS: Final = ("group", "general", "subsidiary")
DETAIL_TYPES: Final = frozenset({"counterparty", "bank_account", "cash_box", "employee"})
BALANCES: Final = frozenset({"debit", "credit", "either"})
_CODE_LENGTH: Final = {"group": 1, "general": 3, "subsidiary": 5}
_CODE_PATTERN: Final = re.compile(r"[1-9][0-9]*")
MAX_ACCOUNT_TITLE_LENGTH: Final = 200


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


@dataclass(frozen=True)
class AccountSpec:
    level: str
    code: str
    title: str
    parent_id: uuid.UUID | None = None
    normal_balance: str | None = None
    detail1: DetailPosition | None = None
    detail2: DetailPosition | None = None
    is_active: bool = True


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
    profile = session.scalar(select(Company.profile).where(Company.id == access.company_id))
    if profile != "commercial":
        raise InvalidInputError(
            "this template is for commercial companies", field_name="template_code"
        )
    lock_chart(session, access.company_id)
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


def list_accounts(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view"
) -> list[ChartAccount]:
    access.require("chart_of_accounts", permission)
    return list(
        session.scalars(
            select(ChartAccount)
            .where(ChartAccount.company_id == access.company_id)
            .order_by(ChartAccount.code)
        )
    )


def lock_chart(
    session: Session, company_id: uuid.UUID, *, for_posting: bool = False
) -> CompanyChart | None:
    """Serialize chart changes and the import cutoff against journal posting."""
    lock = func.pg_advisory_xact_lock_shared if for_posting else func.pg_advisory_xact_lock
    session.execute(
        select(lock(func.hashtext("didban.chart_of_accounts"), func.hashtext(str(company_id))))
    )
    return session.get(CompanyChart, company_id)


def _require_unposted_chart(session: Session, company_id: uuid.UUID) -> None:
    if (
        session.scalar(
            select(ChartAccount.id)
            .where(ChartAccount.company_id == company_id, ChartAccount.has_postings.is_(True))
            .limit(1)
        )
        is not None
    ):
        raise ConflictError("a posted chart cannot be imported")


def _account_query(company_id: uuid.UUID, account_id: uuid.UUID) -> Select[tuple[ChartAccount]]:
    return select(ChartAccount).where(
        ChartAccount.company_id == company_id, ChartAccount.id == account_id
    )


def _validate_code(spec: AccountSpec) -> None:
    expected_length = _CODE_LENGTH.get(spec.level)
    if expected_length is None:
        raise InvalidInputError("invalid level", field_name="level")
    if (
        len(spec.code) != expected_length
        or _CODE_PATTERN.fullmatch(spec.code) is None
        or spec.code.endswith("00")
    ):
        raise InvalidInputError("invalid full account code for this level", field_name="code")


def _validate_posting_fields(spec: AccountSpec) -> None:
    if spec.level != "subsidiary":
        for field in ("normal_balance", "detail1", "detail2"):
            if getattr(spec, field) is not None:
                raise InvalidInputError(
                    "only subsidiary accounts have posting fields", field_name=field
                )
        return
    if spec.normal_balance not in BALANCES:
        raise InvalidInputError("normal balance is required", field_name="normal_balance")
    for field in ("detail1", "detail2"):
        detail = getattr(spec, field)
        if detail is not None and detail.type not in DETAIL_TYPES:
            raise InvalidInputError("invalid floating detail type", field_name=field)
    if spec.detail2 is not None and (
        spec.detail1 is None or spec.detail1.type == spec.detail2.type
    ):
        raise InvalidInputError(
            "the two detail positions need different types", field_name="detail2"
        )


def _validate_account(
    session: Session,
    company_id: uuid.UUID,
    spec: AccountSpec,
    *,
    existing: ChartAccount | None = None,
) -> str:
    _validate_code(spec)
    _validate_posting_fields(spec)
    title = spec.title.strip()
    if not title or len(title) > MAX_ACCOUNT_TITLE_LENGTH or "\x00" in title:
        raise InvalidInputError(
            f"account title must be 1 to {MAX_ACCOUNT_TITLE_LENGTH} characters", field_name="title"
        )
    if spec.level == "group":
        if spec.parent_id is not None:
            raise InvalidInputError("a group does not have a parent", field_name="parent_id")
    elif spec.parent_id is None:
        raise InvalidInputError("a parent account is required", field_name="parent_id")
    else:
        parent = session.scalar(_account_query(company_id, spec.parent_id))
        parent_level = LEVELS[LEVELS.index(spec.level) - 1]
        if parent is None or parent.level != parent_level:
            raise InvalidInputError(
                "a parent of the preceding level is required", field_name="parent_id"
            )
        if spec.is_active and not parent.is_active:
            raise InvalidInputError("an active parent account is required", field_name="parent_id")
        if parent.code != _parent_code(spec.level, spec.code):
            raise InvalidInputError("the code must extend the parent code", field_name="code")

    if existing is None or existing.code != spec.code:
        if (
            session.scalar(
                select(ChartAccount.id).where(
                    ChartAccount.company_id == company_id, ChartAccount.code == spec.code
                )
            )
            is not None
        ):
            raise ConflictError("account code already exists", field_name="code")
    return title


def _write_account_fields(account: ChartAccount, spec: AccountSpec, title: str) -> None:
    account.code = spec.code
    account.parent_id = spec.parent_id
    account.title = title
    account.normal_balance = spec.normal_balance
    account.detail1_type = spec.detail1.type if spec.detail1 else None
    account.detail1_required = bool(spec.detail1 and spec.detail1.required)
    account.detail2_type = spec.detail2.type if spec.detail2 else None
    account.detail2_required = bool(spec.detail2 and spec.detail2.required)


def _audit_account(
    session: Session, access: CompanyAccess, account: ChartAccount, action: str
) -> None:
    record_audit(
        session,
        access,
        event=f"chart_of_accounts.account_{action}",
        detail={"account_id": str(account.id), "code": account.code, "version": account.version},
    )


def create_account(
    session: Session,
    access: CompanyAccess,
    *,
    spec: AccountSpec,
    action: Literal["create", "import"] = "create",
) -> ChartAccount:
    access.require("chart_of_accounts", action)
    if not spec.is_active:
        access.require("chart_of_accounts", "delete")
    lock_chart(session, access.company_id)
    session.execute(
        insert(CompanyChart)
        .values(
            company_id=access.company_id,
            template_code="custom" if action == "import" else "manual",
            template_version=1,
            created_by=access.actor.user_id,
        )
        .on_conflict_do_nothing(index_elements=["company_id"])
    )
    if action == "import":
        _require_unposted_chart(session, access.company_id)
    title = _validate_account(session, access.company_id, spec)
    account = ChartAccount(
        id=uuid.uuid4(),
        company_id=access.company_id,
        level=spec.level,
        is_active=spec.is_active,
        updated_by=access.actor.user_id,
    )
    _write_account_fields(account, spec, title)
    session.add(account)
    session.flush()
    _audit_account(session, access, account, "created")
    return account


def _editable_account(
    session: Session, access: CompanyAccess, *, account_id: uuid.UUID, version: int, action: str
) -> ChartAccount:
    access.require("chart_of_accounts", action)
    lock_chart(session, access.company_id)
    account = session.scalar(
        _account_query(access.company_id, account_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if account is None:
        raise NotFoundError("account not found")
    if account.version != version:
        raise ConflictError("the account was changed by someone else", field_name="version")
    return account


def _has_children(session: Session, account: ChartAccount, *, active_only: bool = False) -> bool:
    query = select(ChartAccount.id).where(
        ChartAccount.company_id == account.company_id, ChartAccount.parent_id == account.id
    )
    if active_only:
        query = query.where(ChartAccount.is_active.is_(True))
    return session.scalar(query.limit(1)) is not None


def _touch_account(account: ChartAccount, access: CompanyAccess) -> None:
    account.version += 1
    account.updated_by = access.actor.user_id
    account.updated_at = datetime.now(UTC)


def update_account(
    session: Session,
    access: CompanyAccess,
    *,
    account_id: uuid.UUID,
    version: int,
    spec: AccountSpec,
) -> ChartAccount:
    account = _editable_account(
        session, access, account_id=account_id, version=version, action="edit"
    )
    if spec.level != account.level:
        raise InvalidInputError("an existing account keeps its level", field_name="level")
    if spec.code != account.code:
        if account.has_postings:
            raise ConflictError("the account code is fixed after posting", field_name="code")
        if _has_children(session, account):
            raise ConflictError("the account has child accounts", field_name="code")
    if spec.parent_id != account.parent_id and account.has_postings:
        raise ConflictError("the account parent is fixed after posting", field_name="parent_id")
    existing_spec = AccountSpec(
        level=account.level,
        code=account.code,
        title=account.title,
        parent_id=account.parent_id,
        normal_balance=account.normal_balance,
        detail1=DetailPosition(account.detail1_type, account.detail1_required)
        if account.detail1_type
        else None,
        detail2=DetailPosition(account.detail2_type, account.detail2_required)
        if account.detail2_type
        else None,
        is_active=account.is_active,
    )
    updated = replace(
        spec,
        title=spec.title.strip(),
        is_active=account.is_active,
    )
    if updated == existing_spec:
        return account
    title = _validate_account(session, access.company_id, updated, existing=account)
    _write_account_fields(account, updated, title)
    _touch_account(account, access)
    session.flush()
    _audit_account(session, access, account, "updated")
    return account


def set_account_activity(
    session: Session,
    access: CompanyAccess,
    *,
    account_id: uuid.UUID,
    version: int,
    is_active: bool,
) -> ChartAccount:
    account = _editable_account(
        session,
        access,
        account_id=account_id,
        version=version,
        action="edit" if is_active else "delete",
    )
    if account.is_active == is_active:
        return account
    if not is_active:
        if _has_children(session, account, active_only=True):
            raise ConflictError("archive the active child accounts first")
        if (
            session.scalar(
                select(ChartAccountRole.role)
                .where(
                    ChartAccountRole.company_id == access.company_id,
                    ChartAccountRole.account_id == account.id,
                )
                .limit(1)
            )
            is not None
        ):
            raise ConflictError("assign the operating roles to another account first")
    elif account.parent_id is not None:
        parent = session.scalar(_account_query(access.company_id, account.parent_id))
        if parent is None or not parent.is_active:
            raise ConflictError("activate the parent account first")
    account.is_active = is_active
    _touch_account(account, access)
    session.flush()
    _audit_account(session, access, account, "reactivated" if is_active else "archived")
    return account


@cache
def operating_roles() -> tuple[str, ...]:
    template_roles = {item.role for item in load_template("commercial").accounts if item.role}
    added_roles = {
        "billed_delivery_obligation",
        "goods_received_not_invoiced",
        "unbilled_sales",
        "inventory_landed_cost",
        "landed_cost_payable",
        "fx_loss",
    }
    return tuple(sorted(template_roles | added_roles))


def list_roles(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view"
) -> list[ChartAccountRole]:
    access.require("chart_of_accounts", permission)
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
    action: Literal["edit", "import"] = "edit",
) -> ChartAccountRole:
    """Map an operating role to another active subsidiary account."""
    access.require("chart_of_accounts", action)
    if lock_chart(session, access.company_id) is None:
        raise NotFoundError("chart not found")
    if action == "import":
        _require_unposted_chart(session, access.company_id)
    mapping = session.get(
        ChartAccountRole,
        (access.company_id, role),
        with_for_update=True,
        populate_existing=True,
    )
    if mapping is None and (version != 0 or role not in operating_roles()):
        raise NotFoundError("operating role not found")
    if mapping is not None and mapping.version != version:
        raise ConflictError("the role was changed by someone else")
    account = session.scalar(_account_query(access.company_id, account_id))
    if account is None:
        raise InvalidInputError("account not found", field_name="account_id")
    if account.level != "subsidiary" or not account.is_active:
        raise InvalidInputError(
            "an operating role needs an active subsidiary account", field_name="account_id"
        )
    if mapping is None:
        mapping = ChartAccountRole(
            company_id=access.company_id,
            role=role,
            account_id=account.id,
            updated_by=access.actor.user_id,
        )
        session.add(mapping)
        previous = None
    elif mapping.account_id == account.id:
        return mapping
    else:
        previous = str(mapping.account_id)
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
            "from": previous,
            "to": str(account.id),
        },
    )
    return mapping
