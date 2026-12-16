"""Adapters from reviewed workbook rows to owning application services."""

from __future__ import annotations

import re
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal, TypedDict

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import jalali
from didban.errors import (
    AccessError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
)
from didban.ledger import chart
from didban.persistence.models import Branch, ChartAccount
from didban.reconciliation import service as reconciliation
from didban.workbooks.workbook import Field, Row, RowError

Kind = Literal[
    "chart",
    "counterparties",
    "items",
    "warehouses",
    "bank-accounts",
    "cashboxes",
    "dimensions",
    "opening-balances",
    "bank-statements",
]

_ASCII_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CHART_LEVELS = {"group": 1, "general": 3, "subsidiary": 5}
_DIMENSIONS = frozenset({"project", "cost_center", "sales_channel"})
_DATE_PATTERN = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", re.ASCII)
_OPENING_LINE_FIELDS = (
    "detail1_id",
    "detail2_id",
    "project_id",
    "cost_center_id",
    "sales_channel_id",
)


@dataclass(frozen=True)
class Target:
    module: str
    fields: tuple[Field, ...]
    record_kind: str | None = None


class Effect(TypedDict):
    row: int | None
    resource: str
    id: str
    version: int


_CODE = Field("code", "کد")
_NAME = Field("name", "نام", aliases=("عنوان", "title"))
_BRANCH = Field("branch_code", "کد شعبه", required=False)
_CURRENCY = Field("currency_code", "کد ارز", required=False)
_ACTIVE = Field("is_active", "فعال", required=False, cell_type="boolean")

TARGETS: dict[Kind, Target] = {
    "chart": Target(
        "chart_of_accounts",
        (
            _CODE,
            Field("title", "عنوان حساب", aliases=("نام حساب", "title")),
            Field("level", "سطح"),
            Field("normal_balance", "ماهیت حساب", required=False),
            Field("detail1_type", "نوع تفصیلی اول", required=False),
            Field("detail1_required", "تفصیلی اول الزامی", required=False, cell_type="boolean"),
            Field("detail2_type", "نوع تفصیلی دوم", required=False),
            Field("detail2_required", "تفصیلی دوم الزامی", required=False, cell_type="boolean"),
            Field("operating_role", "نقش عملیاتی", required=False),
            _ACTIVE,
        ),
    ),
    "counterparties": Target("counterparties", (_CODE, _NAME, _ACTIVE), "counterparty"),
    "items": Target("items", (_CODE, _NAME, Field("unit", "واحد کالا"), _ACTIVE), "item"),
    "warehouses": Target("warehouses", (_CODE, _NAME, _BRANCH, _ACTIVE), "warehouse"),
    "bank-accounts": Target(
        "bank_accounts", (_CODE, _NAME, _BRANCH, _CURRENCY, _ACTIVE), "bank_account"
    ),
    "cashboxes": Target("cashboxes", (_CODE, _NAME, _BRANCH, _CURRENCY, _ACTIVE), "cash_box"),
    "dimensions": Target("dimensions", (Field("kind", "نوع بُعد"), _CODE, _NAME, _ACTIVE)),
    "bank-statements": Target(
        "reconciliation",
        (
            Field("bank_account_id", "شناسهٔ حساب بانکی"),
            Field("date", "تاریخ گردش", cell_type="date"),
            Field("calendar", "تقویم تاریخ", required=False),
            Field("amount_irr", "مبلغ علامت‌دار (ریال)", cell_type="amount"),
            Field("external_id", "شناسهٔ تراکنش بانکی"),
            Field("description", "شرح تراکنش"),
        ),
    ),
    "opening-balances": Target(
        "journals",
        (
            Field("date", "تاریخ سند", cell_type="date"),
            Field("calendar", "تقویم تاریخ", required=False),
            Field("account_code", "کد حساب"),
            Field("side", "بدهکار یا بستانکار"),
            Field("amount", "مبلغ", cell_type="amount"),
            Field("unit", "واحد مبلغ"),
            _BRANCH,
            Field("detail1_id", "شناسهٔ تفصیلی اول", required=False),
            Field("detail2_id", "شناسهٔ تفصیلی دوم", required=False),
            Field("project_id", "شناسهٔ پروژه", required=False),
            Field("cost_center_id", "شناسهٔ مرکز هزینه", required=False),
            Field("sales_channel_id", "شناسهٔ کانال فروش", required=False),
            Field("description", "شرح ردیف", required=False),
        ),
    ),
}


def _choice(value: str | None, choices: dict[str, str], field: str) -> str:
    if value is not None and value.casefold() in choices:
        return choices[value.casefold()]
    raise InvalidInputError("unsupported value", field_name=field)


def _boolean(values: dict[str, str | None], key: str, *, default: bool = False) -> bool:
    value = values.get(key)
    if value is None:
        return default
    return (
        _choice(
            value,
            {word: "true" for word in ("true", "1", "بله", "فعال")}
            | {word: "false" for word in ("false", "0", "خیر", "غیرفعال")},
            key,
        )
        == "true"
    )


def _branch(session: Session, access: CompanyAccess, code: str | None) -> uuid.UUID | None:
    if code is None:
        return None
    branch = session.scalar(
        select(Branch).where(
            Branch.company_id == access.company_id, Branch.code == code, Branch.is_active
        )
    )
    if branch is None or not access.can_see_branch(branch.id):
        raise InvalidInputError("branch is unavailable", field_name="branch_code")
    return branch.id


def _positions(values: dict[str, str | None], index: int) -> chart.DetailPosition | None:
    type_field, required_field = f"detail{index}_type", f"detail{index}_required"
    kind, required = values[type_field], _boolean(values, required_field)
    if kind is not None:
        return chart.DetailPosition(kind, required)
    if required:
        raise InvalidInputError("a required detail position needs a type", field_name=type_field)
    return None


def _chart_writer(session: Session, access: CompanyAccess) -> Callable[[Row], Effect]:
    known = dict(
        session.execute(
            select(ChartAccount.code, ChartAccount.id).where(
                ChartAccount.company_id == access.company_id
            )
        ).all()
    )

    def write(row: Row) -> Effect:
        values = row.values
        code = (values["code"] or "").translate(_ASCII_DIGITS)
        level = _choice(
            values["level"],
            {
                "group": "group",
                "general": "general",
                "subsidiary": "subsidiary",
                "گروه": "group",
                "کل": "general",
                "معین": "subsidiary",
            },
            "level",
        )
        if len(code) != _CHART_LEVELS[level] or not re.fullmatch(r"[1-9][0-9]*", code):
            raise InvalidInputError("invalid code for level", field_name="code")
        if code in known:
            raise ConflictError("an account already uses this code", field_name="code")
        parent_code = code[:-2]
        parent_id = known.get(parent_code)
        if parent_code and parent_id is None:
            raise InvalidInputError("the parent account is missing", field_name="code")
        normal_balance = values["normal_balance"]
        if normal_balance is not None:
            normal_balance = _choice(
                normal_balance,
                {
                    "debit": "debit",
                    "credit": "credit",
                    "either": "either",
                    "بدهکار": "debit",
                    "بستانکار": "credit",
                    "دوطرفه": "either",
                },
                "normal_balance",
            )
        account = chart.create_account(
            session,
            access,
            spec=chart.AccountSpec(
                level=level,
                code=code,
                title=values["title"] or "",
                parent_id=parent_id,
                normal_balance=normal_balance,
                detail1=_positions(values, 1),
                detail2=_positions(values, 2),
                is_active=_boolean(values, "is_active", default=True),
            ),
            action="import",
        )
        if role := values["operating_role"]:
            chart.set_role_account(
                session, access, role=role, account_id=account.id, version=0, action="import"
            )
        known[code] = account.id
        return {
            "row": row.row,
            "resource": "chart",
            "id": str(account.id),
            "version": account.version,
        }

    return write


def _record_writer(
    session: Session, access: CompanyAccess, target: Target
) -> Callable[[Row], Effect]:
    from didban.company import master_data  # noqa: PLC0415

    def write(row: Row) -> Effect:
        values = row.values
        kind = target.record_kind or _choice(
            values.get("kind"), {item: item for item in _DIMENSIONS}, "kind"
        )
        result = master_data.create_record(
            session,
            access,
            kind=kind,
            values=master_data.RecordInput(
                code=values["code"] or "",
                name=values["name"] or "",
                branch_id=_branch(session, access, values.get("branch_code")),
                currency_code=values.get("currency_code"),
                unit=values.get("unit"),
                is_active=_boolean(values, "is_active", default=True),
            ),
            action="import",
        )
        return {"row": row.row, "resource": kind, "id": str(result.id), "version": result.version}

    return write


def _row_error(row: Row, exc: AccessError) -> Row:
    if isinstance(exc, ConflictError):
        code = "duplicate" if exc.field_name in {"code", "external_id"} else "conflict"
    elif isinstance(exc, PermissionDeniedError):
        code = "forbidden"
    elif isinstance(exc, NotFoundError):
        code = "not_found"
    else:
        code = "invalid_value"
    return replace(
        row, errors=[*row.errors, RowError(exc.field_name, code)], duplicate=code == "duplicate"
    )


def _identity(kind: Kind, row: Row) -> tuple[str | None, str | None]:
    code = row.values["code"]
    if kind == "chart" and code is not None:
        code = code.translate(_ASCII_DIGITS)
    return row.values.get("kind"), code


def _duplicate_rows(kind: Kind, rows: list[Row]) -> list[Row]:
    identities = Counter(_identity(kind, row) for row in rows if row.values["code"] is not None)
    return [
        replace(row, errors=[*row.errors, RowError("code", "duplicate")], duplicate=True)
        if identities[_identity(kind, row)] > 1
        else row
        for row in rows
    ]


def _resources(
    session: Session, access: CompanyAccess, kind: Kind, rows: list[Row], *, preview: bool
) -> tuple[list[Row], list[Effect]]:
    rows = _duplicate_rows(kind, rows)
    writer = (
        _chart_writer(session, access)
        if kind == "chart"
        else _record_writer(session, access, TARGETS[kind])
    )
    ordered = (
        sorted(rows, key=lambda row: len(row.values["code"] or "")) if kind == "chart" else rows
    )
    return _write_rows(session, rows, ordered, writer, preview=preview)


def _write_rows(
    session: Session,
    rows: list[Row],
    ordered: list[Row],
    writer: Callable[[Row], Effect],
    *,
    preview: bool,
) -> tuple[list[Row], list[Effect]]:
    effects: list[Effect] = []
    checked: dict[int, Row] = {}
    transaction = session.begin_nested()
    try:
        for original in ordered:
            row = original
            if not row.errors:
                try:
                    with session.begin_nested():
                        effect = writer(row)
                    effects.append(effect)
                except AccessError as exc:
                    row = _row_error(row, exc)
            checked[row.row] = row
    except BaseException:
        transaction.rollback()
        raise
    if preview or any(row.errors for row in checked.values()):
        transaction.rollback()
    else:
        transaction.commit()
    return [checked[row.row] for row in rows], sorted(
        effects, key=lambda effect: effect["row"] or 0
    )


def _bank_statements(
    session: Session,
    access: CompanyAccess,
    rows: list[Row],
    import_id: uuid.UUID,
    version: int,
    *,
    preview: bool,
) -> tuple[list[Row], list[Effect]]:
    inputs: dict[int, reconciliation.StatementInput] = {}
    checked: list[Row] = []
    for original in rows:
        row = original
        if not row.errors:
            values = row.values
            try:
                bank_id = _identifier(values["bank_account_id"], "bank_account_id")
                if bank_id is None:
                    raise InvalidInputError("select a bank account", field_name="bank_account_id")
                inputs[row.row] = reconciliation.StatementInput(
                    bank_account_id=bank_id,
                    value_date=_financial_date(values["date"] or "", values["calendar"]),
                    amount_irr=(
                        (values["amount_irr"] or "")
                        .translate(_ASCII_DIGITS)
                        .replace("\N{MINUS SIGN}", "-")
                    ),
                    external_id=values["external_id"] or "",
                    description=values["description"] or "",
                )
            except AccessError as exc:
                row = _row_error(row, exc)
        checked.append(row)

    identities = {
        number: (values.bank_account_id.int, values.external_id)
        for number, values in inputs.items()
    }
    counts = Counter(identities.values())
    checked = [
        replace(row, errors=[RowError("external_id", "duplicate")], duplicate=True)
        if counts[identities.get(row.row, (0, ""))] > 1
        else row
        for row in checked
    ]

    def write(row: Row) -> Effect:
        record = reconciliation.create(
            session,
            access,
            request_key=f"bank-workbook:{uuid.uuid4()}",
            values=inputs[row.row],
            source=reconciliation.WorkbookSource(import_id, version, row.row),
        )
        return {
            "row": row.row,
            "resource": "bank_statement_line",
            "id": str(record.id),
            "version": 1,
        }

    # Concurrent workbooks take conflicting bank transaction keys in the same order.
    ordered = sorted(checked, key=lambda row: identities.get(row.row, (0, "")))
    return _write_rows(session, checked, ordered, write, preview=preview)


def _financial_date(value: str, calendar: str | None) -> date:
    candidate = _DATE_PATTERN.fullmatch(value.translate(_ASCII_DIGITS))
    if candidate is None:
        raise InvalidInputError("expected a YYYY-MM-DD date", field_name="date")
    year, month, day = map(int, candidate.groups())
    normalized = _choice(
        calendar or "gregorian",
        {
            "gregorian": "gregorian",
            "miladi": "gregorian",
            "میلادی": "gregorian",
            "jalali": "jalali",
            "solar": "jalali",
            "جلالی": "jalali",
            "شمسی": "jalali",
        },
        "calendar",
    )
    try:
        if normalized == "jalali":
            return jalali.to_gregorian(jalali.JalaliDate(year, month, day))
        return date(year, month, day)
    except ValueError as exc:
        raise InvalidInputError("date is invalid", field_name="date") from exc


def _identifier(value: str | None, field: str) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise InvalidInputError("expected a record identifier", field_name=field) from exc


def _opening_row_error(rows: list[Row], exc: AccessError) -> None:
    if isinstance(exc, ConflictError) and str(exc) == "fiscal period is closed":
        rows[0] = replace(rows[0], errors=[RowError("date", "fiscal_period_closed")])
        return
    index = 0
    field = exc.field_name
    if match := re.fullmatch(r"lines\.(\d+)\.(\w+)", field or ""):
        index = min(int(match[1]), len(rows) - 1)
        field = match[2]
    fields = {"account_id": "account_code", "branch_id": "branch_code", "document_date": "date"}
    if field is not None:
        field = fields.get(field, field)
    rows[index] = _row_error(rows[index], type(exc)(str(exc), field_name=field))


def _opening(
    session: Session, access: CompanyAccess, rows: list[Row], import_id: uuid.UUID, *, preview: bool
) -> tuple[list[Row], list[Effect]]:
    from didban.ledger import journals  # noqa: PLC0415

    accounts = dict(
        session.execute(
            select(ChartAccount.code, ChartAccount.id).where(
                ChartAccount.company_id == access.company_id, ChartAccount.level == "subsidiary"
            )
        ).all()
    )
    origin: tuple[date, uuid.UUID | None] | None = None
    lines: list[journals.LineInput] = []
    checked: list[Row] = []
    for original in rows:
        row = original
        if not row.errors:
            try:
                values = row.values
                context = (
                    _financial_date(values["date"] or "", values["calendar"]),
                    _branch(session, access, values["branch_code"]),
                )
                if origin is not None and context != origin:
                    field = "date" if context[0] != origin[0] else "branch_code"
                    raise InvalidInputError(
                        "opening rows must share the same date and branch", field_name=field
                    )
                code = (values["account_code"] or "").translate(_ASCII_DIGITS)
                account_id = accounts.get(code)
                if account_id is None:
                    raise InvalidInputError(
                        "subsidiary account is unavailable", field_name="account_code"
                    )
                lines.append(
                    journals.LineInput(
                        account_id=account_id,
                        side=_choice(
                            values["side"],
                            {
                                "debit": "debit",
                                "credit": "credit",
                                "بدهکار": "debit",
                                "بستانکار": "credit",
                            },
                            "side",
                        ),
                        amount=(
                            (values["amount"] or "").translate(_ASCII_DIGITS).replace("\u066b", ".")
                        ),
                        unit=_choice(
                            values["unit"],
                            {
                                "rial": "rial",
                                "irr": "rial",
                                "ریال": "rial",
                                "toman": "toman",
                                "irt": "toman",
                                "تومان": "toman",
                            },
                            "unit",
                        ),
                        description=values["description"],
                        **{
                            field: _identifier(values[field], field)
                            for field in _OPENING_LINE_FIELDS
                        },
                    )
                )
                origin = context
            except AccessError as exc:
                row = _row_error(row, exc)
        checked.append(row)
    if origin is None or any(row.errors for row in checked):
        return checked, []
    counts = Counter(lines)
    if any(count > 1 for count in counts.values()):
        return [
            replace(row, errors=[RowError(None, "duplicate")], duplicate=True)
            if counts[line] > 1
            else row
            for row, line in zip(checked, lines, strict=True)
        ], []
    statement = journals.DraftInput(
        document_date=origin[0],
        branch_id=origin[1],
        description="مانده‌های افتتاحیه",
        lines=tuple(lines),
    )
    try:
        if preview:
            journals.validate_import_draft(session, access, kind="opening", draft=statement)
            return checked, []
        created = journals.create_import_draft(
            session,
            access,
            kind="opening",
            draft=statement,
            request_key=f"import:{import_id}",
            source_id=import_id,
        )
    except AccessError as exc:
        if not preview and isinstance(exc, (ConflictError, PermissionDeniedError)):
            raise
        _opening_row_error(checked, exc)
        return checked, []
    return checked, [
        {
            "row": None,
            "resource": "journal",
            "id": str(created.journal.id),
            "version": created.revision.version,
        }
    ]


def apply_rows(
    session: Session,
    access: CompanyAccess,
    kind: Kind,
    rows: list[Row],
    import_id: uuid.UUID,
    version: int,
    *,
    preview: bool,
) -> tuple[list[Row], list[Effect]]:
    access.require(TARGETS[kind].module, "import")
    if kind == "opening-balances":
        return _opening(session, access, rows, import_id, preview=preview)
    if kind == "bank-statements":
        return _bank_statements(session, access, rows, import_id, version, preview=preview)
    return _resources(session, access, kind, rows, preview=preview)
