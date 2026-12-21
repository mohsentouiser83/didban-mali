"""Export the complete, currently authorized ledger and reference data sets."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from io import BytesIO
from typing import Literal

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import master_data
from didban.company import service as company_settings
from didban.errors import InvalidInputError
from didban.ledger import chart, journals, ledger_reports
from didban.ledger.journal_inputs import money
from didban.workbooks.targets import TARGETS

ReportKind = Literal["trial-balance", "journal-ledger", "dimension-balances"]
ReferenceKind = Literal[
    "chart",
    "account-roles",
    "counterparties",
    "items",
    "warehouses",
    "bank-accounts",
    "cashboxes",
    "dimensions",
    "employees",
]
Kind = ReferenceKind | ReportKind | Literal["journals"]
JournalStatus = Literal["draft", "posted"]

_DIMENSIONS = ("project", "cost_center", "sales_channel")
_MAX_WORKSHEET_DATA_ROWS = 1_048_575
_LEVEL = {"group": "گروه", "general": "کل", "subsidiary": "معین"}
_BALANCE = {"debit": "بدهکار", "credit": "بستانکار", "either": "دوطرفه"}
_DETAIL = {
    "counterparty": "طرف حساب",
    "bank_account": "حساب بانکی",
    "cash_box": "صندوق",
    "employee": "پرسنل",
}
_MASTER_KIND = {"project": "پروژه", "cost_center": "مرکز هزینه", "sales_channel": "کانال فروش"}
_JOURNAL_KIND = {
    "manual": "عادی",
    "opening": "افتتاحیه",
    "closing": "اختتامیه",
    "template": "الگو",
    "reversal": "برگشت",
    "replacement": "جایگزین",
}
_COVERAGE = {
    "branch_scope": "محدودیت دسترسی به شعبه",
    "confidential_scope": "محدودیت دسترسی به اسناد محرمانه",
    "missing_period": "بخشی از بازه دورهٔ مالی ثبت‌شده ندارد",
}


@dataclass(frozen=True)
class ExportTable:
    columns: tuple[str, ...]
    rows: Iterable[tuple[object, ...]]
    basis: tuple[tuple[str, object], ...] = ()


def _append(sheet, values: Iterable[object]) -> None:
    cells = []
    for original in values:
        value = str(original) if isinstance(original, (date, uuid.UUID)) else original
        cell = WriteOnlyCell(sheet, value=value)
        if isinstance(value, str):
            cell.data_type = "s"
            cell.number_format = "@"
        cells.append(cell)
    sheet.append(cells)


def xlsx(table: ExportTable) -> bytes:
    book = Workbook(write_only=True)
    sheet_name = "جدول"

    def data_sheet(number: int):
        sheet = book.create_sheet(f"{sheet_name} {number}")
        sheet.sheet_view.rightToLeft = True
        sheet.freeze_panes = "A2"
        _append(sheet, table.columns)
        return sheet

    sheet = data_sheet(1)
    for index, row in enumerate(table.rows):
        if index and index % _MAX_WORKSHEET_DATA_ROWS == 0:
            sheet = data_sheet(index // _MAX_WORKSHEET_DATA_ROWS + 1)
        _append(sheet, row)
    if table.basis:
        details = book.create_sheet("مبنای گزارش")
        details.sheet_view.rightToLeft = True
        for item in table.basis:
            _append(details, item)
    encoded = BytesIO()
    book.save(encoded)
    return encoded.getvalue()


def _yes_no(value: bool) -> str:
    return "بله" if value else "خیر"


def _chart(session: Session, access: CompanyAccess, *, roles: bool) -> ExportTable:
    accounts = chart.list_accounts(session, access, permission="export")
    if roles:
        by_id = {account.id: account for account in accounts}
        mappings = chart.list_roles(session, access, permission="export")
        return ExportTable(
            ("نقش عملیاتی", "کد حساب", "عنوان حساب", "شناسهٔ حساب", "نسخهٔ نگاشت"),
            (
                (
                    mapping.role,
                    by_id[mapping.account_id].code,
                    by_id[mapping.account_id].title,
                    mapping.account_id,
                    mapping.version,
                )
                for mapping in mappings
            ),
        )
    return ExportTable(
        (
            "کد حساب",
            "عنوان",
            "سطح",
            "ماهیت",
            "نوع تفصیلی اول",
            "تفصیلی اول الزامی",
            "نوع تفصیلی دوم",
            "تفصیلی دوم الزامی",
            "فعال",
            "شناسهٔ حساب",
        ),
        (
            (
                account.code,
                account.title,
                _LEVEL[account.level],
                _BALANCE.get(account.normal_balance or ""),
                _DETAIL.get(account.detail1_type or ""),
                _yes_no(account.detail1_required),
                _DETAIL.get(account.detail2_type or ""),
                _yes_no(account.detail2_required),
                _yes_no(account.is_active),
                account.id,
            )
            for account in accounts
        ),
    )


def references(
    session: Session,
    access: CompanyAccess,
    kind: ReferenceKind,
    *,
    branch_id: uuid.UUID | None,
    dimension: ledger_reports.Dimension | None,
) -> ExportTable:
    if kind in {"chart", "account-roles"}:
        return _chart(session, access, roles=kind == "account-roles")
    if kind == "dimensions":
        if dimension is not None and dimension not in _DIMENSIONS:
            raise InvalidInputError("unsupported master data dimension", field_name="dimension")
        records = (
            record
            for item in ((dimension,) if dimension is not None else _DIMENSIONS)
            for record in master_data.list_records(session, access, kind=item, permission="export")
        )
        return ExportTable(
            ("نوع بُعد", "کد", "نام", "فعال", "شناسه"),
            (
                (
                    _MASTER_KIND[record.kind],
                    record.code,
                    record.name,
                    _yes_no(record.is_active),
                    record.id,
                )
                for record in records
            ),
        )
    record_kind = "employee" if kind == "employees" else TARGETS[kind].record_kind
    if record_kind is None:
        raise RuntimeError("workbook export target is missing")
    records = master_data.list_records(
        session, access, kind=record_kind, branch_id=branch_id, permission="export"
    )
    if kind == "items":
        return ExportTable(
            ("کد", "نام", "واحد پایه", "خدمت", "فعال", "شناسه"),
            ((record.code, record.name, record.unit, _yes_no(record.is_service),
              _yes_no(record.is_active), record.id) for record in records),
        )
    if kind == "warehouses":
        codes = {record.id: record.code for record in records}
        return ExportTable(
            ("کد", "نام", "شناسهٔ شعبه", "کد انبار اصلی", "فعال", "شناسه"),
            ((record.code, record.name, record.branch_id, codes.get(record.parent_warehouse_id),
              _yes_no(record.is_active), record.id) for record in records),
        )
    return ExportTable(
        ("کد", "نام", "واحد پایه", "ارز", "شناسهٔ شعبه", "فعال", "شناسه"),
        (
            (
                record.code,
                record.name,
                record.unit,
                record.currency_code,
                record.branch_id,
                _yes_no(record.is_active),
                record.id,
            )
            for record in records
        ),
    )


def journal_list(
    session: Session,
    access: CompanyAccess,
    *,
    fiscal_year: int | None,
    status: JournalStatus | None,
    search: str | None = None,
) -> ExportTable:
    records = journals.journal_export_rows(
        session, access, fiscal_year=fiscal_year, status=status, search=search
    )
    unit = company_settings.ensure_settings(session, access).display_unit
    status_label = {"draft": "پیش‌نویس", "posted": "ثبت قطعی"}
    all_statuses = "همهٔ وضعیت‌ها"  # noqa: RUF001 - Persian label
    return ExportTable(
        (
            "شمارهٔ سند",
            "تاریخ میلادی",
            "نوع سند",
            "سال مالی",
            "وضعیت",
            "جمع بدهکار",
            "جمع بستانکار",
            "شمارهٔ پیش‌نویس",
            "شرح",
            "نسخهٔ سند",
            "نسخهٔ تنظیمات",
            "اثر انگشت نسخه",
            "شناسهٔ سند",
            "شناسهٔ منبع",
            "شناسهٔ شعبه",
        ),
        (
            (
                journal.number or f"D-{journal.id}",
                revision.document_date,
                _JOURNAL_KIND[journal.kind],
                revision.fiscal_year,
                status_label["posted" if journal.posted_at else "draft"],
                display_amount(money(debit), unit),
                display_amount(money(credit), unit),
                f"D-{journal.id}",
                revision.description,
                revision.version,
                revision.settings_version,
                revision.digest,
                journal.id,
                journal.source_id,
                revision.branch_id,
            )
            for journal, revision, debit, credit in records
        ),
        basis=(
            ("فیلتر سال مالی", fiscal_year),
            ("فیلتر وضعیت", status_label[status] if status else all_statuses),
            *([("جست‌وجو", search)] if search else []),
            ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
        ),
    )


def display_amount(raw: str, unit: str) -> str:
    if unit == "IRR":
        return raw
    with localcontext() as context:
        context.prec = 70
        return money(Decimal(raw).scaleb(-1))


def ledger_export_basis(basis: ledger_reports.Basis) -> tuple[tuple[str, object], ...]:
    return (
        ("سال مالی", basis.fiscal_year),
        ("از تاریخ میلادی", basis.start_date),
        ("تا تاریخ میلادی", basis.end_date),
        ("واحد مبلغ", "تومان" if basis.display_unit == "IRT" else "ریال"),
        ("نسخهٔ تنظیمات", basis.settings_version),
        ("نسخهٔ سیاست", basis.policy_version),
        ("زمان محاسبه به وقت هماهنگ جهانی", basis.calculated_at),
        ("شناسهٔ شعبه", basis.branch_id),
        ("پوشش محدود", _yes_no(basis.coverage_limited)),
        ("علت محدودیت", "، ".join(_COVERAGE[reason] for reason in basis.coverage_reasons)),
    )


def _trial(session: Session, access: CompanyAccess, filters: ledger_reports.Filters) -> ExportTable:
    result = ledger_reports.trial_balance(session, access, filters, permission="export")
    unit = result.basis.display_unit
    return ExportTable(
        (
            "کد حساب",
            "عنوان حساب",
            "ماهیت",
            "انتظامی",
            "افتتاحیهٔ بدهکار",
            "افتتاحیهٔ بستانکار",
            "گردش بدهکار",
            "گردش بستانکار",
            "ماندهٔ بدهکار",
            "ماندهٔ بستانکار",
            "شناسهٔ حساب",
        ),
        (
            (
                row.account_code,
                row.account_title,
                _BALANCE[row.normal_balance],
                _yes_no(row.is_memorandum),
                display_amount(row.opening_debit_irr, unit),
                display_amount(row.opening_credit_irr, unit),
                display_amount(row.debit_irr, unit),
                display_amount(row.credit_irr, unit),
                display_amount(row.closing_debit_irr, unit),
                display_amount(row.closing_credit_irr, unit),
                row.account_id,
            )
            for row in result.rows
        ),
        basis=ledger_export_basis(result.basis),
    )


def _ledger(
    session: Session,
    access: CompanyAccess,
    filters: ledger_reports.Filters,
    account_id: uuid.UUID | None,
) -> ExportTable:
    result = ledger_reports.activity(
        session, access, filters, account_id=account_id, offset=0, limit=None, permission="export"
    )
    unit = result.basis.display_unit
    return ExportTable(
        (
            "شمارهٔ سند",
            "تاریخ میلادی",
            "نوع سند",
            "شناسهٔ شعبه",
            "ردیف",
            "کد حساب",
            "عنوان حساب",
            "بدهکار یا بستانکار",
            "مبلغ",
            "شرح",
            "شناسهٔ تفصیلی اول",
            "شناسهٔ تفصیلی دوم",
            "شناسهٔ پروژه",
            "شناسهٔ مرکز هزینه",
            "شناسهٔ کانال فروش",
            "شناسهٔ سند",
            "شناسهٔ منبع",
            "شناسهٔ سند الگو",
            "شناسهٔ سند برگشت‌شده",
            "شناسهٔ سند جایگزین‌شده",
        ),
        (
            (
                row.number,
                row.document_date,
                _JOURNAL_KIND[row.kind],
                row.branch_id,
                row.position,
                row.account_code,
                row.account_title,
                _BALANCE[row.side],
                display_amount(row.amount_irr, unit),
                row.description,
                row.detail1_id,
                row.detail2_id,
                row.project_id,
                row.cost_center_id,
                row.sales_channel_id,
                row.journal_id,
                row.source_id,
                row.template_origin_id,
                row.reverses_id,
                row.replaces_id,
            )
            for row in result.rows
        ),
        basis=(*ledger_export_basis(result.basis), ("فیلتر شناسهٔ حساب", account_id)),
    )


def report(
    session: Session,
    access: CompanyAccess,
    kind: ReportKind,
    filters: ledger_reports.Filters,
    *,
    account_id: uuid.UUID | None,
    dimension: ledger_reports.Dimension | None,
) -> ExportTable:
    if kind == "trial-balance":
        return _trial(session, access, filters)
    if kind == "journal-ledger":
        return _ledger(session, access, filters, account_id)
    selected_dimension = dimension or "branch"
    result = ledger_reports.dimension_balances(
        session, access, filters, dimension=selected_dimension, permission="export"
    )
    unit = result.basis.display_unit
    return ExportTable(
        ("بُعد", "بدهکار", "بستانکار", "شناسه"),
        (
            (
                row.dimension_label or "تخصیص‌نیافته",
                display_amount(row.debit_irr, unit),
                display_amount(row.credit_irr, unit),
                row.dimension_id,
            )
            for row in result.rows
        ),
        basis=(*ledger_export_basis(result.basis), ("نوع بُعد", selected_dimension)),
    )
