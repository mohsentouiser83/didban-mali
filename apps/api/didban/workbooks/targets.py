"""Adapters from reviewed workbook rows to owning application services."""

from __future__ import annotations

import re
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from functools import partial
from typing import Literal, NotRequired, TypedDict, cast, get_args

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.budgets import purchases as purchase_budgets
from didban.company import jalali
from didban.errors import (
    AccessError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
)
from didban.fixed_assets import register as assets
from didban.inventory import opening as opening_inventory
from didban.inventory import replenishment
from didban.ledger import chart
from didban.ledger.journal_inputs import LineInput, line_amount, optional_text, required_text
from didban.payroll import personnel
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import Branch, ChartAccount
from didban.reconciliation import service as reconciliation
from didban.settlement import opening_invoices
from didban.settlement import service as settlements
from didban.tax import fiscal_comparisons
from didban.trade import documents, orders
from didban.treasury import checks
from didban.workbooks.workbook import Field, Row, RowError

Kind = Literal[
    "chart",
    "counterparties",
    "items",
    "warehouses",
    "bank-accounts",
    "cashboxes",
    "dimensions",
    "manual-journals",
    "opening-balances",
    "opening-assets",
    "opening-checks",
    "opening-inventory",
    "opening-invoices",
    "opening-foreign-invoices",
    "bank-statements",
    "purchase-orders",
    "purchase-budgets",
    "replenishment-policies",
    "settlement-drafts",
    "sales-orders",
    "fiscal-invoice-observations",
    "employees",
    "employment-agreements",
    "payroll-attendance",
]

ORDER_KINDS: dict[Kind, orders.OrderKind] = {"purchase-orders": "purchase", "sales-orders": "sale"}

_ASCII_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_DIMENSIONS = frozenset({"project", "cost_center", "sales_channel"})
_DATE_PATTERN = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", re.ASCII)
_JOURNAL_DIMENSION_FIELDS = (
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
    work_date: NotRequired[str]


_CODE = Field("code", "کد")
_NAME = Field("name", "نام", aliases=("عنوان", "title"))
_BRANCH = Field("branch_code", "کد شعبه", required=False)
_CURRENCY = Field("currency_code", "کد ارز", required=False)
_ACTIVE = Field("is_active", "فعال", required=False, cell_type="boolean")
_PARENT_WAREHOUSE = Field("parent_warehouse_code", "کد انبار اصلی", required=False)
_PAYROLL_EVIDENCE_FIELDS = (
    Field("employee_id", "شناسهٔ کارمند"),
    Field("previous_version", "نسخهٔ فعلی", cell_type="amount"),
    Field("calendar", "تقویم تاریخ", required=False),
    Field("evidence", "مرجع مدرک"),
)
_OPENING_INVOICE_FIELDS = (
    Field("reference", "شماره فاکتور مبدأ"),
    Field("direction", "دریافتنی یا پرداختنی"),
    Field("counterparty_id", "شناسهٔ طرف حساب"),
    Field("invoice_date", "تاریخ فاکتور", cell_type="date"),
    Field("due_date", "تاریخ سررسید", required=False, cell_type="date"),
    Field("calendar", "تقویم تاریخ", required=False),
    Field("amount_irr", "ماندهٔ باز (ریال)", cell_type="amount"),
    Field("source_journal_id", "شناسهٔ سند افتتاحیه"),
    Field("source_position", "شماره ردیف سند افتتاحیه", cell_type="amount"),
    Field("evidence", "مرجع مدرک"),
)
_JOURNAL_FIELDS = (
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
)
_STOCK_FIELDS = (
    Field("stock_item_id", "شناسهٔ کالا", required=False),
    Field("stock_warehouse_id", "شناسهٔ انبار", required=False),
    Field("stock_lot_id", "شناسهٔ سری ساخت", required=False),
    Field("stock_quantity", "مقدار موجودی به واحد پایه", required=False, cell_type="amount"),
)
_ORDER_FIELDS = (
    Field("order_reference", "شناسهٔ سفارش در فایل مبدأ"),
    Field("line_number", "شماره ردیف سفارش", cell_type="amount"),
    Field("date", "تاریخ سفارش", cell_type="date"),
    Field("calendar", "تقویم تاریخ", required=False),
    Field("counterparty_id", "شناسهٔ طرف حساب"),
    _BRANCH,
    Field("contract_id", "شناسهٔ قرارداد", required=False),
    Field("item_id", "شناسهٔ کالا"),
    Field("quantity", "تعداد", cell_type="amount"),
    Field("unit_price_irr", "بهای واحد (ریال)", cell_type="amount"),
)
_ORDER_HEADER_FIELDS = ("date", "calendar", "counterparty_id", "contract_id", "sales_channel_id")

TARGETS: dict[Kind, Target] = {
    "settlement-drafts": Target("settlements", (
        Field("reference", "مرجع دریافت یا پرداخت"),
        Field("direction", "دریافت یا پرداخت"),
        Field("date", "تاریخ دریافت یا پرداخت", cell_type="date"),
        Field("calendar", "تقویم تاریخ", required=False),
        _BRANCH,
        Field("counterparty_id", "شناسهٔ طرف حساب"),
        Field("instrument_kind", "نوع ابزار پرداخت"),
        Field("instrument_id", "شناسهٔ ابزار پرداخت"),
        Field("order_id", "شناسهٔ سفارش", required=False),
        Field("amount_irr", "مبلغ ریالی", cell_type="amount"),
        Field("bank_fee_irr", "کارمزد بانکی (ریال)", required=False, cell_type="amount"),
        _CURRENCY,
        Field("original_amount", "مبلغ ارزی", required=False, cell_type="amount"),
        Field("rate_date", "تاریخ نرخ ارز", required=False, cell_type="date"),
        Field("rate_version", "نسخهٔ نرخ ارز", required=False, cell_type="amount"),
        Field("rate_irr", "نرخ ارز به ریال", required=False, cell_type="amount"),
        Field("rate_source", "منبع نرخ ارز", required=False),
    )),
    "replenishment-policies": Target("inventory", (
        Field("item_id", "شناسهٔ کالا"),
        Field("warehouse_id", "شناسهٔ انبار"),
        _BRANCH,
        Field("minimum_quantity", "حداقل موجودی", cell_type="amount"),
        Field("maximum_quantity", "حداکثر موجودی", cell_type="amount"),
        Field("lead_time_days", "زمان تأمین به روز", cell_type="amount"),
        Field("enabled", "فعال", required=False, cell_type="boolean"),
        Field("version", "نسخهٔ فعلی", required=False, cell_type="amount"),
    )),
    "purchase-budgets": Target("budgets", (
        Field("fiscal_year", "سال مالی", cell_type="amount"),
        _BRANCH,
        Field("project_id", "شناسهٔ پروژه", required=False),
        Field("cost_center_id", "شناسهٔ مرکز هزینه", required=False),
        Field("previous_version", "نسخهٔ فعلی", cell_type="amount"),
        Field("limit_irr", "سقف خرید (ریال)", cell_type="amount"),
        Field("overrun_policy", "رویه عبور از سقف"),
        Field("evidence", "مرجع مدرک"),
    )),
    "employees": Target("payroll", (_CODE, _NAME, _ACTIVE), "employee"),
    "employment-agreements": Target("payroll", (
        *_PAYROLL_EVIDENCE_FIELDS,
        Field("reference", "شماره قرارداد"),
        Field("signed_on", "تاریخ امضا", cell_type="date"),
        Field("effective_from", "آغاز اعتبار", cell_type="date"),
        Field("effective_through", "پایان اعتبار", required=False, cell_type="date"),
        Field("job_title", "عنوان شغل"),
        Field("workplace", "محل کار"),
        Field("wage_basis", "مبنای مزد"),
        Field("base_wage_irr", "مزد پایه (ریال)", cell_type="amount"),
        Field("working_terms", "شرایط کار"),
        Field("additional_terms", "شرایط تکمیلی", required=False),
    )),
    "payroll-attendance": Target("payroll", (
        *_PAYROLL_EVIDENCE_FIELDS,
        Field("work_date", "تاریخ کار", cell_type="date"),
        Field("regular_minutes", "کارکرد عادی (دقیقه)", cell_type="amount"),
        Field("overtime_minutes", "اضافه‌کار (دقیقه)", required=False, cell_type="amount"),
        Field("paid_leave_minutes", "مرخصی با حقوق (دقیقه)", required=False, cell_type="amount"),
        Field("unpaid_leave_minutes", "مرخصی بدون حقوق (دقیقه)", required=False,
              cell_type="amount"),
    )),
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
    "items": Target("items", (_CODE, _NAME, Field("unit", "واحد کالا"),
                             Field("is_service", "خدمت", required=False, cell_type="boolean"),
                             _ACTIVE), "item"),
    "warehouses": Target(
        "warehouses", (_CODE, _NAME, _BRANCH, _PARENT_WAREHOUSE, _ACTIVE), "warehouse"
    ),
    "bank-accounts": Target(
        "bank_accounts", (_CODE, _NAME, _BRANCH, _CURRENCY, _ACTIVE), "bank_account"
    ),
    "cashboxes": Target("cashboxes", (_CODE, _NAME, _BRANCH, _CURRENCY, _ACTIVE), "cash_box"),
    "dimensions": Target("dimensions", (Field("kind", "نوع بُعد"), _CODE, _NAME, _ACTIVE)),
    "opening-assets": Target(
        "fixed_assets",
        (
            _CODE,
            _NAME,
            Field("category_id", "شناسهٔ طبقهٔ دارایی"),
            Field("parent_asset_id", "شناسهٔ دارایی اصلی", required=False),
            Field("serial_number", "شماره سریال", required=False),
            Field("location", "محل استقرار"),
            Field("custodian", "مسئول نگهداری", required=False),
            Field("acquired_on", "تاریخ تحصیل", cell_type="date"),
            Field("calendar", "تقویم تاریخ", required=False),
            Field("source_journal_id", "شناسهٔ سند افتتاحیه"),
            Field("cost_position", "شماره ردیف بهای تمام‌شده"),
            Field("cost_irr", "بهای تمام‌شده (ریال)", cell_type="amount"),
            Field("accumulated_position", "شماره ردیف استهلاک انباشته", required=False),
            Field("opening_accumulated_irr", "استهلاک انباشته (ریال)", required=False,
                  cell_type="amount"),
            Field("in_service_on", "تاریخ بهره‌برداری", required=False, cell_type="date"),
            Field("method", "روش استهلاک", required=False),
            Field("life_days", "عمر مفید باقی‌مانده (روز)", required=False),
            Field("expected_units", "کل تولید مورد انتظار باقی‌مانده", required=False),
            Field("residual_irr", "ارزش باقی‌مانده (ریال)", required=False, cell_type="amount"),
            Field("evidence", "مرجع مدرک"),
        ),
    ),
    "opening-checks": Target(
        "treasury",
        (
            Field("reference", "شناسهٔ چک"),
            Field("direction", "دریافتی یا پرداختی"),
            Field("counterparty_id", "شناسهٔ طرف حساب"),
            _BRANCH,
            Field("instrument_date", "تاریخ صدور", cell_type="date"),
            Field("due_date", "تاریخ سررسید", cell_type="date"),
            Field("calendar", "تقویم تاریخ", required=False),
            Field("amount_irr", "مبلغ چک (ریال)", cell_type="amount"),
            Field("checkbook_id", "شناسهٔ دسته‌چک", required=False),
            Field("leaf_number", "شماره برگه", required=False, cell_type="amount"),
            Field("source_journal_id", "شناسهٔ سند افتتاحیه"),
            Field("source_position", "شماره ردیف سند افتتاحیه", cell_type="amount"),
            Field("evidence", "مرجع مدرک"),
        ),
    ),
    "opening-invoices": Target("settlements", _OPENING_INVOICE_FIELDS),
    "opening-foreign-invoices": Target(
        "settlements",
        (
            *_OPENING_INVOICE_FIELDS,
            Field("currency_code", "کد ارز"),
            Field("original_amount", "مانده به ارز مبدأ", cell_type="amount"),
            Field("rate_date", "تاریخ نرخ دفتری", cell_type="date"),
            Field("rate_version", "نسخهٔ نرخ دفتری", cell_type="amount"),
        ),
    ),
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
    "manual-journals": Target("journals", (
        *_JOURNAL_FIELDS,
        Field("journal_description", "شرح سند", required=False),
    )),
    "opening-balances": Target("journals", _JOURNAL_FIELDS),
    "opening-inventory": Target("inventory", _JOURNAL_FIELDS + _STOCK_FIELDS),
    "purchase-orders": Target("purchasing", _ORDER_FIELDS),
    "sales-orders": Target(
        "sales",
        (
            *_ORDER_FIELDS,
            Field("sales_channel_id", "شناسهٔ کانال فروش", required=False),
            Field("price_rule_id", "شناسهٔ قاعدهٔ قیمت", required=False),
        ),
    ),
    "fiscal-invoice-observations": Target(
        "tax",
        (
            Field("direction", "خرید یا فروش"),
            _BRANCH,
            Field("fiscal_id", "شماره منحصر به فرد مالیاتی"),
            Field("subject", "موضوع صورت‌حساب"),
            Field("reference_fiscal_id", "شماره مالیاتی مرجع", required=False),
            Field("report_version", "نسخهٔ گزارش مبدأ"),
            Field("date", "تاریخ صورت‌حساب", cell_type="date"),
            Field("calendar", "تقویم تاریخ", required=False),
            Field("company_economic_code", "شماره اقتصادی شرکت", required=False),
            Field("counterparty_economic_code", "شماره اقتصادی طرف حساب", required=False),
            Field("net_irr", "مبلغ خالص (ریال)", cell_type="amount"),
            Field("vat_irr", "مالیات ارزش افزوده (ریال)", cell_type="amount"),
            Field("other_levies_irr", "سایر عوارض (ریال)", cell_type="amount"),
            Field("gross_irr", "مبلغ کل (ریال)", cell_type="amount"),
            Field("observed_status", "وضعیت مشاهده‌شده"),
            Field("status_reference", "مرجع وضعیت", required=False),
            Field("reason", "دلیل", required=False),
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


def _branch(
    session: Session, access: CompanyAccess, code: str | None, *, active: bool = True,
) -> uuid.UUID | None:
    if code is None:
        return None
    query = select(Branch).where(Branch.company_id == access.company_id, Branch.code == code)
    if active:
        query = query.where(Branch.is_active)
    branch = session.scalar(query)
    if branch is None or not access.can_see_branch(branch.id):
        raise InvalidInputError("branch is unavailable", field_name="branch_code")
    return branch.id


def _positions(values: dict[str, str | None], index: int) -> chart.DetailPosition | None:
    type_field, required_field = f"detail{index}_type", f"detail{index}_required"
    kind, required = values[type_field], _boolean(values, required_field)
    if kind is not None:
        return chart.DetailPosition("any" if kind == "تفصیلی" else kind, required)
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
        if code in known:
            raise ConflictError("an account already uses this code", field_name="code")
        parent_id = None
        if level != "group":
            parent_id = known.get(code[:-2]) or known.get(code[:-3])
        if level != "group" and parent_id is None:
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
            chart.import_role_account(session, access, role=role, account_id=account.id)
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
        parent_id = None
        if kind == "warehouse" and (parent_code := values.get("parent_warehouse_code")):
            parent = session.scalar(select(MasterDataRecord).where(
                MasterDataRecord.company_id == access.company_id,
                MasterDataRecord.kind == "warehouse",
                MasterDataRecord.code == parent_code,
                MasterDataRecord.is_active.is_(True),
                MasterDataRecord.parent_warehouse_id.is_(None),
            ))
            if parent is None or not access.can_see_branch(parent.branch_id):
                raise InvalidInputError(
                    "parent warehouse is unavailable", field_name="parent_warehouse_code"
                )
            parent_id = parent.id
        result = master_data.create_record(
            session,
            access,
            kind=kind,
            values=master_data.RecordInput(
                code=values["code"] or "",
                name=values["name"] or "",
                branch_id=_branch(session, access, values.get("branch_code")),
                parent_warehouse_id=parent_id,
                currency_code=values.get("currency_code"),
                unit=values.get("unit"),
                is_service=_boolean(values, "is_service", default=False),
                is_active=_boolean(values, "is_active", default=True),
            ),
        )
        return {"row": row.row, "resource": kind, "id": str(result.id), "version": result.version}

    return write


def _row_error(row: Row, exc: AccessError) -> Row:
    if isinstance(exc, ConflictError):
        code = (
            "duplicate"
            if exc.field_name in {
                "code", "external_id", "order_reference", "reference", "source_row",
            }
            else "conflict"
        )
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
    if kind == "warehouses":
        ordered = sorted(rows, key=lambda row: bool(row.values.get("parent_warehouse_code")))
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


def _financial_date(value: str, calendar: str | None, field: str = "date") -> date:
    candidate = _DATE_PATTERN.fullmatch(value.translate(_ASCII_DIGITS))
    if candidate is None:
        raise InvalidInputError("expected a YYYY-MM-DD date", field_name=field)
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
        raise InvalidInputError("date is invalid", field_name=field) from exc


def _fiscal_identifier(values: dict[str, str | None], field: str, pattern: str) -> str | None:
    value = values[field]
    if value is not None and not re.fullmatch(pattern, value.translate(_ASCII_DIGITS)):
        raise InvalidInputError("invalid fiscal identifier", field_name=field)
    return value.translate(_ASCII_DIGITS) if value is not None else None


def _fiscal_amount(values: dict[str, str | None], field: str) -> Decimal:
    amount = (values[field] or "").translate(_ASCII_DIGITS)
    if not re.fullmatch(fiscal_comparisons.RIAL_PATTERN, amount):
        raise InvalidInputError("provide a nonnegative whole rial amount", field_name=field)
    return Decimal(amount)


def _fiscal_observations(
    session: Session, access: CompanyAccess, rows: list[Row], source_sha256: str, *,
    preview: bool,
) -> tuple[list[Row], list[Effect]]:
    identities = {kind: kind for kind in get_args(orders.OrderKind)}
    subjects = {kind: kind for kind in get_args(fiscal_comparisons.Subject)}
    statuses = {kind: kind for kind in get_args(fiscal_comparisons.ObservationStatus)}

    def write(row: Row) -> Effect:
        values = row.values
        comparison = fiscal_comparisons.compare(
            session, access, fiscal_comparisons.ComparisonInput(
                direction=cast(
                    orders.OrderKind, _choice(values["direction"], identities, "direction"),
                ),
                branch_id=_branch(session, access, values["branch_code"], active=False),
                fiscal_id=_fiscal_identifier(
                    values, "fiscal_id", fiscal_comparisons.FISCAL_ID_PATTERN,
                ) or "",
                subject=cast(
                    fiscal_comparisons.Subject, _choice(values["subject"], subjects, "subject"),
                ),
                reference_fiscal_id=_fiscal_identifier(
                    values, "reference_fiscal_id", fiscal_comparisons.FISCAL_ID_PATTERN,
                ),
                source_sha256=source_sha256,
                source_row=row.row,
                observation=fiscal_comparisons.Observation(
                    report_version=values["report_version"] or "",
                    document_date=_financial_date(values["date"] or "", values["calendar"]),
                    company_economic_code=_fiscal_identifier(
                        values, "company_economic_code", fiscal_comparisons.ECONOMIC_CODE_PATTERN,
                    ),
                    counterparty_economic_code=_fiscal_identifier(
                        values, "counterparty_economic_code",
                        fiscal_comparisons.ECONOMIC_CODE_PATTERN,
                    ),
                    net_irr=_fiscal_amount(values, "net_irr"),
                    vat_irr=_fiscal_amount(values, "vat_irr"),
                    other_levies_irr=_fiscal_amount(values, "other_levies_irr"),
                    gross_irr=_fiscal_amount(values, "gross_irr"),
                    observed_status=cast(fiscal_comparisons.ObservationStatus, _choice(
                        values["observed_status"], statuses, "observed_status",
                    )),
                    status_reference=values["status_reference"],
                    reason=values["reason"],
                ),
                invoice=None,
            ),
        )
        return {
            "row": row.row, "resource": "fiscal_invoice_comparison",
            "id": str(comparison.id), "version": comparison.version,
        }

    # Reserve the file rows before comparing tax IDs. A simultaneous single-row
    # comparison locks its source row before the tax ID as well.
    fiscal_comparisons.lock_source_rows(
        session, access.company_id, source_sha256, (row.row for row in rows if not row.errors),
    )
    ordered = sorted(rows, key=lambda row: (
        (row.values["fiscal_id"] or "").translate(_ASCII_DIGITS), row.row,
    ))
    return _write_rows(session, rows, ordered, write, preview=preview)


def _identifier(value: str | None, field: str) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise InvalidInputError("expected a record identifier", field_name=field) from exc


def _required_id(values: dict[str, str | None], field: str) -> uuid.UUID:
    result = _identifier(values.get(field), field)
    if result is None:
        raise InvalidInputError("select a record", field_name=field)
    return result


def _positive_integer(value: str, field: str, *, digits: int = 9) -> int:
    normalized = value.translate(_ASCII_DIGITS)
    if not re.fullmatch(rf"[0-9]{{1,{digits}}}", normalized) or int(normalized) < 1:
        raise InvalidInputError("expected a positive whole number", field_name=field)
    return int(normalized)


def _nonnegative_integer(value: str, field: str, *, digits: int = 9) -> int:
    normalized = value.translate(_ASCII_DIGITS)
    if not re.fullmatch(rf"[0-9]{{1,{digits}}}", normalized):
        raise InvalidInputError("expected a nonnegative whole number", field_name=field)
    return int(normalized)


def _budget_rows(
    session: Session, access: CompanyAccess, rows: list[Row], *, preview: bool,
) -> tuple[list[Row], list[Effect]]:
    scopes, checked = {}, []
    for parsed in rows:
        row = parsed
        if not row.errors:
            values = row.values
            try:
                scopes[row.row] = purchase_budgets.Scope(
                    _positive_integer(values["fiscal_year"], "fiscal_year", digits=4),
                    _branch(session, access, values["branch_code"]),
                    _identifier(values["project_id"], "project_id"),
                    _identifier(values["cost_center_id"], "cost_center_id"),
                )
            except AccessError as exc:
                row = _row_error(row, exc)
        checked.append(row)
    duplicates = Counter(scopes.values())
    checked = [
        replace(row, errors=[*row.errors, RowError("fiscal_year", "duplicate")], duplicate=True)
        if duplicates[scopes.get(row.row)] > 1 else row
        for row in checked
    ]

    def write(row: Row) -> Effect:
        values = row.values
        policy = _choice(values["overrun_policy"], {
            "block": "block", "allow_exception": "allow_exception",
            "مسدود": "block", "مجاز با تأیید": "allow_exception",
        }, "overrun_policy")
        revision, _ = purchase_budgets.revise(
            session, access, scopes[row.row], purchase_budgets.RevisionInput(
                _nonnegative_integer(values["previous_version"], "previous_version"),
                Decimal(_nonnegative_integer(values["limit_irr"], "limit_irr", digits=24)),
                cast(purchase_budgets.OverrunPolicy, policy), values["evidence"],
            ),
        )
        return {
            "row": row.row, "resource": "purchase_budget", "id": str(revision.budget_id),
            "version": revision.version,
        }

    def lock_order(row: Row) -> tuple[int, str]:
        scope = scopes.get(row.row)
        return (scope.fiscal_year, str(scope.branch_id)) if scope else (0, "")

    return _write_rows(session, checked, sorted(checked, key=lock_order), write, preview=preview)


def _settlement_drafts(
    session: Session, access: CompanyAccess, rows: list[Row],
    import_id: uuid.UUID, version: int, *, preview: bool,
) -> tuple[list[Row], list[Effect]]:
    seen: set[tuple] = set()

    def write(row: Row) -> Effect:
        data = row.values
        direction = _choice(data["direction"], {
            "receipt": "receipt", "دریافت": "receipt", "payment": "payment", "پرداخت": "payment",
        }, "direction")
        instrument = _choice(data["instrument_kind"], {
            "cash_box": "cash_box", "صندوق": "cash_box",
            "bank_account": "bank_account", "حساب بانکی": "bank_account",
            "check": "check", "چک": "check",
            "payment_channel": "payment_channel", "کانال دریافت": "payment_channel",
            "کانال پرداخت": "payment_channel",
        }, "instrument_kind")
        order_id = _identifier(data["order_id"], "order_id")
        rate_version = data["rate_version"]
        rate_date = data["rate_date"]
        values = settlements.SettlementInput(
            direction=cast(settlements.Direction, direction),
            settlement_date=_financial_date(data["date"], data["calendar"]),
            branch_id=_branch(session, access, data["branch_code"]),
            counterparty_id=_required_id(data, "counterparty_id"),
            instrument_kind=cast(settlements.InstrumentKind, instrument),
            instrument_id=_required_id(data, "instrument_id"),
            amount_irr=data["amount_irr"].translate(_ASCII_DIGITS),
            bank_fee_irr=(data.get("bank_fee_irr") or "").translate(_ASCII_DIGITS) or None,
            reference=data["reference"],
            currency_code=data["currency_code"],
            original_amount=data["original_amount"].translate(_ASCII_DIGITS)
            if data["original_amount"] else None,
            settlement_rate_effective_date=(
                _financial_date(rate_date, data["calendar"], "rate_date") if rate_date else None
            ),
            settlement_rate_version=(
                _positive_integer(rate_version, "rate_version") if rate_version else None
            ),
            settlement_rate_irr=data["rate_irr"].translate(_ASCII_DIGITS)
            if data["rate_irr"] else None,
            settlement_rate_source=data["rate_source"],
            purchase_order_id=order_id if direction == "payment" else None,
            sales_order_id=order_id if direction == "receipt" else None,
        )
        identity = (
            values.direction, values.settlement_date, values.branch_id, values.counterparty_id,
            values.instrument_kind, values.instrument_id, values.reference,
        )
        if identity in seen:
            raise ConflictError(
                "duplicate settlement reference in the workbook", field_name="reference",
            )
        settlement = settlements.create(
            session, access, request_key=f"system:workbook:{import_id}:{version}:{row.row}",
            values=values, importing=True,
        )
        seen.add(identity)
        return {"row": row.row, "resource": "settlement", "id": str(settlement.id), "version": 1}

    return _write_rows(session, rows, rows, write, preview=preview)


def _replenishment_rows(
    session: Session, access: CompanyAccess, rows: list[Row], *, preview: bool,
) -> tuple[list[Row], list[Effect]]:
    policies: dict[int, replenishment.PolicyInput] = {}
    checked = []
    for row in rows:
        if row.errors:
            checked.append(row)
            continue
        values = row.values
        try:
            warehouse_id = _required_id(values, "warehouse_id")
            warehouse = documents.get_active_warehouse(session, access, warehouse_id)
            branch_id = _branch(session, access, values["branch_code"]) or warehouse.branch_id
            version = values["version"]
            policies[row.row] = replenishment.PolicyInput(
                item_id=_required_id(values, "item_id"),
                warehouse_id=warehouse_id,
                branch_id=branch_id,
                minimum_quantity=orders.parse_decimal(
                    values["minimum_quantity"].translate(_ASCII_DIGITS), "minimum_quantity",
                ),
                maximum_quantity=orders.parse_decimal(
                    values["maximum_quantity"].translate(_ASCII_DIGITS), "maximum_quantity",
                ),
                lead_time_days=_nonnegative_integer(values["lead_time_days"], "lead_time_days"),
                enabled=_boolean(values, "enabled", default=True),
                version=_positive_integer(version, "version") if version else None,
            )
        except AccessError as exc:
            checked.append(_row_error(row, exc))
        else:
            checked.append(row)

    def scope(row: Row) -> tuple[str, str, str]:
        value = policies.get(row.row)
        if value is None:
            return "", "", ""
        return str(value.warehouse_id), str(value.item_id), str(value.branch_id)

    duplicates = Counter(scope(row) for row in checked if row.row in policies)
    checked = [
        replace(row, errors=[*row.errors, RowError("item_id", "duplicate")], duplicate=True)
        if duplicates[scope(row)] > 1 else row
        for row in checked
    ]

    def write(row: Row) -> Effect:
        saved = replenishment.save_policy(session, access, policies[row.row], importing=True)
        return {
            "row": row.row, "resource": "replenishment_policy", "id": str(saved.id),
            "version": saved.version,
        }

    return _write_rows(session, checked, sorted(checked, key=scope), write, preview=preview)


def _employment_agreement(session: Session, access: CompanyAccess, row: Row) -> Effect:
    values = row.values
    employee = _required_id(values, "employee_id")
    calendar = values["calendar"]
    through = values["effective_through"]
    bases = {basis: basis for basis in get_args(personnel.WageBasis)}
    agreement = personnel.save_agreement(session, access, employee, personnel.AgreementInput(
        version=_nonnegative_integer(values["previous_version"] or "", "previous_version"),
        reference=values["reference"] or "",
        signed_on=_financial_date(values["signed_on"] or "", calendar, "signed_on"),
        effective_from=_financial_date(values["effective_from"] or "", calendar, "effective_from"),
        effective_through=(
            _financial_date(through, calendar, "effective_through") if through else None
        ),
        job_title=values["job_title"] or "",
        workplace=values["workplace"] or "",
        wage_basis=cast(personnel.WageBasis, _choice(values["wage_basis"], bases, "wage_basis")),
        base_wage_irr=(values["base_wage_irr"] or "").translate(_ASCII_DIGITS),
        working_terms=values["working_terms"] or "",
        additional_terms=values["additional_terms"],
        evidence=values["evidence"] or "",
    ))
    return {"row": row.row, "resource": "employment_agreement", "id": str(employee),
            "version": agreement.version}


def _payroll_attendance(session: Session, access: CompanyAccess, row: Row) -> Effect:
    values = row.values
    employee = _required_id(values, "employee_id")
    day = _financial_date(values["work_date"] or "", values["calendar"], "work_date")
    minutes = {
        field: _nonnegative_integer(values[field] or "0", field, digits=4)
        for field in (
            "regular_minutes", "overtime_minutes", "paid_leave_minutes", "unpaid_leave_minutes",
        )
    }
    entry = personnel.save_attendance(session, access, employee, day, personnel.AttendanceInput(
        version=_nonnegative_integer(values["previous_version"] or "", "previous_version"),
        evidence=values["evidence"] or "",
        **minutes,
    ))
    return {"row": row.row, "resource": "payroll_attendance", "id": str(employee),
            "version": entry.version, "work_date": day.isoformat()}


def _payroll_records(
    session: Session, access: CompanyAccess, rows: list[Row], *,
    preview: bool, writer: Callable[[Session, CompanyAccess, Row], Effect],
) -> tuple[list[Row], list[Effect]]:
    ordered = sorted(rows, key=lambda row: ((row.values["employee_id"] or "").lower(), row.row))
    return _write_rows(session, rows, ordered, partial(writer, session, access), preview=preview)


def _order_lines(
    group: list[Row], checked: dict[int, Row],
) -> list[tuple[Row, orders.OrderLineInput]]:
    header = group[0].values
    lines: dict[int, tuple[Row, orders.OrderLineInput]] = {}
    for row in group:
        if row.errors:
            continue
        values = row.values
        try:
            for field in _ORDER_HEADER_FIELDS:
                if values.get(field) != header.get(field):
                    raise InvalidInputError("order header differs across rows", field_name=field)
            position = _positive_integer(values["line_number"] or "", "line_number")
            if position in lines:
                raise InvalidInputError("order line number is repeated", field_name="line_number")
            lines[position] = (row, orders.OrderLineInput(
                item_id=_required_id(values, "item_id"),
                quantity=(values["quantity"] or "").translate(_ASCII_DIGITS),
                unit_price_irr=(values["unit_price_irr"] or "").translate(_ASCII_DIGITS),
                price_rule_id=_identifier(values.get("price_rule_id"), "price_rule_id"),
            ))
        except AccessError as exc:
            checked[row.row] = _row_error(row, exc)
    return [lines[position] for position in sorted(lines)]


def _order_drafts(
    session: Session,
    access: CompanyAccess,
    kind: orders.OrderKind,
    rows: list[Row],
    import_id: uuid.UUID,
    version: int,
    *,
    preview: bool,
) -> tuple[list[Row], list[Effect]]:
    checked = {row.row: row for row in rows}
    groups: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for row in rows:
        if reference := row.values["order_reference"]:
            groups[(row.values["branch_code"] or "", reference)].append(row)

    drafts: dict[int, tuple[str, orders.OrderDraftInput]] = {}
    source_lines: dict[int, list[Row]] = {}
    for (branch_code, source_reference), group in sorted(groups.items()):
        anchor = group[0]
        header = anchor.values
        ordered = _order_lines(group, checked)
        if any(checked[row.row].errors for row in group):
            continue
        try:
            reference = required_text(source_reference, "order_reference", maximum=120)
            draft = orders.OrderDraftInput(
                order_date=_financial_date(header["date"] or "", header["calendar"]),
                branch_id=_branch(session, access, branch_code or None),
                counterparty_id=_required_id(header, "counterparty_id"),
                contract_id=_identifier(header["contract_id"], "contract_id"),
                sales_channel_id=_identifier(header.get("sales_channel_id"), "sales_channel_id"),
                lines=tuple(line for _, line in ordered),
            )
        except AccessError as exc:
            checked[anchor.row] = _row_error(anchor, exc)
            continue
        drafts[anchor.row] = (reference, draft)
        source_lines[anchor.row] = [row for row, _ in ordered]

    anchors = [checked[number] for number in drafts]
    anchors.sort(key=lambda row: (str(drafts[row.row][1].branch_id), drafts[row.row][0]))

    def write(row: Row) -> Effect:
        reference, draft = drafts[row.row]
        created = orders.create_draft(
            session, access, kind=kind, request_key=f"workbook:{import_id}:{row.row}",
            draft=draft, source=orders.WorkbookSource(import_id, version, reference),
        ).summary
        return {"row": row.row, "resource": "trade_order", "id": str(created.id),
                "version": created.version}

    results, effects = _write_rows(
        session, anchors, anchors, write,
        preview=preview or any(row.errors for row in checked.values()),
    )
    for anchor in results:
        for error in anchor.errors:
            field = error.field or ""
            if field.startswith("lines."):
                _, index, cell = field.split(".", maxsplit=2)
                original = source_lines[anchor.row][int(index)]
                checked[original.row] = replace(
                    original, errors=[*original.errors, RowError(cell, error.code)],
                )
            else:
                checked[anchor.row] = anchor
    return [checked[row.row] for row in rows], effects


def _opening_assets(
    session: Session, access: CompanyAccess, rows: list[Row], *, preview: bool
) -> tuple[list[Row], list[Effect]]:
    def write(row: Row) -> Effect:
        values = row.values
        accumulated = values["accumulated_position"]
        evidence = values["evidence"] or ""
        asset = assets.register(
            session,
            access,
            assets.AssetInput(
                code=values["code"] or "",
                name=values["name"] or "",
                category_id=_required_id(values, "category_id"),
                parent_asset_id=_identifier(values.get("parent_asset_id"), "parent_asset_id"),
                serial_number=values["serial_number"],
                location=values["location"] or "",
                custodian=values["custodian"],
                acquired_on=_financial_date(
                    values["acquired_on"] or "", values["calendar"], "acquired_on"
                ),
                basis="opening",
                source_journal_id=_required_id(values, "source_journal_id"),
                cost_position=_positive_integer(values["cost_position"] or "", "cost_position"),
                cost_irr=(values["cost_irr"] or "").translate(_ASCII_DIGITS),
                accumulated_position=(
                    _positive_integer(accumulated, "accumulated_position") if accumulated else None
                ),
                opening_accumulated_irr=(
                    (values["opening_accumulated_irr"] or "0").translate(_ASCII_DIGITS)
                ),
                evidence=evidence,
            ),
        )
        if any(values.get(field) is not None for field in (
            "in_service_on", "method", "life_days", "residual_irr", "expected_units"
        )):
            method = _choice(values["method"], {
                "straight_line": "straight_line", "nondepreciable": "nondepreciable",
                "declining_balance": "declining_balance", "double_declining": "double_declining",
                "sum_of_years": "sum_of_years", "units_of_production": "units_of_production",
            }, "method")
            lifetime = values["life_days"]
            assets.commission(
                session, access, asset.id,
                assets.CommissioningInput(
                    in_service_on=_financial_date(
                        values["in_service_on"] or "", values["calendar"], "in_service_on"
                    ),
                    method=cast(assets.Method, method),
                    life_days=_positive_integer(lifetime, "life_days") if lifetime else None,
                    expected_units=(
                        (values.get("expected_units") or "").translate(_ASCII_DIGITS) or None
                    ),
                    residual_irr=(values["residual_irr"] or "0").translate(_ASCII_DIGITS),
                    evidence=evidence,
                ),
            )
        return {"row": row.row, "resource": "fixed_asset", "id": str(asset.id), "version": 1}

    checked = _duplicate_rows("opening-assets", rows)
    ordered = sorted(checked, key=lambda row: (
        row.values["source_journal_id"] or "", row.values["code"] or ""
    ))
    return _write_rows(session, checked, ordered, write, preview=preview)


def _opening_checks(
    session: Session, access: CompanyAccess, rows: list[Row], import_id: uuid.UUID, *,
    preview: bool,
) -> tuple[list[Row], list[Effect]]:
    def write(row: Row) -> Effect:
        values = row.values
        direction = _choice(values["direction"], {
            "receipt": "receipt", "payment": "payment", "دریافتی": "receipt", "پرداختی": "payment",
        }, "direction")
        leaf = values["leaf_number"]
        record = checks.create(
            session, access, request_key=f"opening-check:{import_id}:{row.row}",
            values=checks.CheckInput(
                direction=cast(checks.Direction, direction),
                branch_id=_branch(session, access, values["branch_code"]),
                counterparty_id=_required_id(values, "counterparty_id"),
                reference=values["reference"] or "",
                evidence=values["evidence"] or "",
                instrument_date=_financial_date(
                    values["instrument_date"] or "", values["calendar"], "instrument_date"
                ),
                due_date=_financial_date(values["due_date"] or "", values["calendar"], "due_date"),
                amount_irr=(values["amount_irr"] or "").translate(_ASCII_DIGITS),
                checkbook_id=_identifier(values["checkbook_id"], "checkbook_id"),
                leaf_number=_positive_integer(leaf, "leaf_number", digits=18) if leaf else None,
            ),
            opening=checks.OpeningSource(
                _required_id(values, "source_journal_id"),
                _positive_integer(values["source_position"] or "", "source_position"),
            ),
        )
        return {"row": row.row, "resource": "treasury_check", "id": str(record.id), "version": 1}

    ordered = sorted(rows, key=lambda row: (
        row.values["source_journal_id"] or "", row.values["reference"] or ""
    ))
    return _write_rows(session, rows, ordered, write, preview=preview)


def _opening_invoices(
    session: Session, access: CompanyAccess, rows: list[Row], *, preview: bool,
) -> tuple[list[Row], list[Effect]]:
    def write(row: Row) -> Effect:
        values = row.values
        direction = _choice(values["direction"], {
            "receipt": "receipt", "payment": "payment",
            "دریافتنی": "receipt", "پرداختنی": "payment",
        }, "direction")
        due_date = values["due_date"]
        foreign = None
        if "currency_code" in values:
            original = (values["original_amount"] or "").translate(_ASCII_DIGITS)
            if not re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,10})?", original):
                raise InvalidInputError(
                    "enter an exact original-currency balance", field_name="original_amount",
                )
            foreign = opening_invoices.ForeignBalance(
                values["currency_code"] or "", Decimal(original),
                _financial_date(values["rate_date"] or "", values["calendar"], "rate_date"),
                _positive_integer(values["rate_version"] or "", "rate_version"),
            )
        record = opening_invoices.register(
            session, access, opening_invoices.InvoiceInput(
                direction=cast(opening_invoices.Direction, direction),
                counterparty_id=_required_id(values, "counterparty_id"),
                source_journal_id=_required_id(values, "source_journal_id"),
                source_position=_positive_integer(
                    values["source_position"] or "", "source_position",
                ),
                invoice_date=_financial_date(
                    values["invoice_date"] or "", values["calendar"], "invoice_date",
                ),
                due_date=_financial_date(due_date, values["calendar"], "due_date")
                if due_date is not None else None,
                reference=values["reference"] or "",
                amount_irr=(values["amount_irr"] or "").translate(_ASCII_DIGITS),
                evidence=values["evidence"] or "",
                foreign=foreign,
            ),
        )
        return {"row": row.row, "resource": "opening_invoice", "id": str(record.id), "version": 1}

    ordered = sorted(rows, key=lambda row: (
        row.values["source_journal_id"] or "", row.values["reference"] or ""
    ))
    return _write_rows(session, rows, ordered, write, preview=preview)


def _journal_row_error(rows: list[Row], exc: AccessError) -> None:
    if isinstance(exc, InvalidInputError) and str(exc) == "opening balances must balance":
        rows[0] = replace(rows[0], errors=[RowError(None, "unbalanced_opening")])
        return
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


def _opening_stock(
    session: Session, access: CompanyAccess, row: Row, line: LineInput,
    day: date, branch_id: uuid.UUID | None, journal_position: int,
) -> opening_inventory.OpeningRow:
    if line.side != "debit":
        raise InvalidInputError("opening stock requires a debit", field_name="side")
    values = row.values
    lot = _identifier(values["stock_lot_id"], "stock_lot_id")
    quantity = (values["stock_quantity"] or "").translate(_ASCII_DIGITS).replace("\u066b", ".")
    if not re.fullmatch(r"[0-9]{1,18}(?:\.[0-9]{1,6})?", quantity):
        raise InvalidInputError("enter an exact stock quantity", field_name="stock_quantity")
    result: opening_inventory.OpeningRow = {
        "row": row.row,
        "journal_position": journal_position,
        "item_id": str(_required_id(values, "stock_item_id")),
        "warehouse_id": str(_required_id(values, "stock_warehouse_id")),
        "lot_id": str(lot) if lot is not None else None,
        "quantity": format(Decimal(quantity).normalize(), "f"),
        "value_irr": str(int(line_amount(line, "amount"))),
        "account_id": str(line.account_id),
    }
    opening_inventory.validate(session, access, result, branch_id=branch_id, day=day)
    return result


def _check_opening_inventory_rows(
    checked: list[Row], lines: list[LineInput], stock: dict[int, opening_inventory.OpeningRow],
) -> None:
    if not stock:
        checked[0] = replace(checked[0], errors=[RowError("stock_quantity", "required")])
        return
    account = next(iter(stock.values()))["account_id"]
    for index, (row, line) in enumerate(zip(checked, lines, strict=True)):
        if str(line.account_id) == account and row.row not in stock:
            checked[index] = replace(row, errors=[RowError("stock_quantity", "required")])


def _journal_description(row: Row, previous: str | None) -> str | None:
    field = "journal_description"
    description = optional_text(row.values.get(field), field) or previous
    if previous is not None and description != previous:
        raise InvalidInputError(
            "journal rows must agree on the journal description", field_name=field,
        )
    return description


def _journal_draft(
    session: Session, access: CompanyAccess, rows: list[Row], import_id: uuid.UUID, *,
    preview: bool, journal_kind: Literal["opening", "manual"], with_inventory: bool,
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
    description = None
    lines: list[journals.LineInput] = []
    stock: dict[int, opening_inventory.OpeningRow] = {}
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
                        "journal rows must share the same date and branch", field_name=field
                    )
                narrative = _journal_description(row, description)
                code = (values["account_code"] or "").translate(_ASCII_DIGITS)
                account_id = accounts.get(code)
                if account_id is None:
                    raise InvalidInputError(
                        "subsidiary account is unavailable", field_name="account_code"
                    )
                line = journals.LineInput(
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
                            for field in _JOURNAL_DIMENSION_FIELDS
                        },
                )
                if with_inventory and any(values[field.key] is not None for field in _STOCK_FIELDS):
                    stock[row.row] = _opening_stock(
                        session, access, row, line, *context, len(lines) + 1,
                    )
                lines.append(line)
                origin = context
                description = narrative
            except AccessError as exc:
                row = _row_error(row, exc)
        checked.append(row)
    if with_inventory and checked and len(lines) == len(checked):
        _check_opening_inventory_rows(checked, lines, stock)
    if origin is None or any(row.errors for row in checked):
        return checked, []
    identities = [
        (
            line,
            tuple(
                value for key, value in stock.get(row.row, {}).items()
                if key not in {"row", "journal_position"}
            ),
        )
        for row, line in zip(checked, lines, strict=True)
    ]
    counts = Counter(identities)
    if any(count > 1 for count in counts.values()):
        return [
            replace(row, errors=[RowError(None, "duplicate")], duplicate=True)
            if counts[line] > 1
            else row
            for row, line in zip(checked, identities, strict=True)
        ], []
    statement = journals.DraftInput(
        document_date=origin[0],
        branch_id=origin[1],
        description=description or ("مانده‌های افتتاحیه" if journal_kind == "opening" else ""),
        lines=tuple(lines),
    )
    try:
        if preview:
            journals.validate_import_draft(session, access, kind=journal_kind, draft=statement)
            return checked, []
        created = journals.create_import_draft(
            session,
            access,
            kind=journal_kind,
            draft=statement,
            request_key=f"import:{import_id}",
            source_id=import_id,
            operation={"workflow": opening_inventory.WORKFLOW, "rows": list(stock.values())}
            if stock else None,
        )
    except AccessError as exc:
        if not preview and isinstance(exc, (ConflictError, PermissionDeniedError)):
            raise
        _journal_row_error(checked, exc)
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
    source_sha256: str,
    preview: bool,
) -> tuple[list[Row], list[Effect]]:
    access.require(TARGETS[kind].module, "create")
    if kind in {"manual-journals", "opening-balances", "opening-inventory"}:
        return _journal_draft(
            session, access, rows, import_id, preview=preview,
            journal_kind="manual" if kind == "manual-journals" else "opening",
            with_inventory=kind == "opening-inventory",
        )
    if kind == "opening-checks":
        return _opening_checks(session, access, rows, import_id, preview=preview)
    row_adapters = {
        "purchase-budgets": _budget_rows,
        "replenishment-policies": _replenishment_rows,
        "settlement-drafts": partial(_settlement_drafts, import_id=import_id, version=version),
        "opening-assets": _opening_assets,
        "opening-invoices": _opening_invoices,
        "opening-foreign-invoices": _opening_invoices,
        "fiscal-invoice-observations": partial(_fiscal_observations, source_sha256=source_sha256),
        "employment-agreements": partial(_payroll_records, writer=_employment_agreement),
        "payroll-attendance": partial(_payroll_records, writer=_payroll_attendance),
    }
    adapter = row_adapters.get(kind)
    if adapter is not None:
        return adapter(session, access, rows, preview=preview)
    if kind == "bank-statements":
        return _bank_statements(session, access, rows, import_id, version, preview=preview)
    if kind in ORDER_KINDS:
        return _order_drafts(session, access, ORDER_KINDS[kind], rows, import_id, version,
                             preview=preview)
    return _resources(session, access, kind, rows, preview=preview)
