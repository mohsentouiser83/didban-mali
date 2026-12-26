"""Financial control exports over the authorized operational table reads."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import service as companies
from didban.errors import InvalidInputError
from didban.inventory import reports as inventory
from didban.ledger import periods
from didban.ledger.journal_inputs import money
from didban.payroll import payments, personnel
from didban.reconciliation import service as reconciliation
from didban.workbooks.exports import ExportTable, display_amount

StockReport = Literal["balances", "cardex"]
_STOCK_BASIS = ("شناسهٔ کالا", "شناسهٔ انبار", "شناسهٔ شعبه", "شناسهٔ سری ساخت", "وضعیت موجودی")
_WAGE_BASIS: dict[personnel.WageBasis, str] = {
    "monthly": "ماهانه",
    "daily": "روزانه",
    "hourly": "ساعتی",
    "piecework": "کارمزدی",
}


def _stock_basis(filters: inventory.StockFilters) -> tuple[tuple[str, object], ...]:
    values = (
        filters.item_id,
        filters.warehouse_id,
        filters.branch_id,
        filters.lot_id,
        filters.stock_state,
    )
    return tuple(
        (label, value)
        for label, value in zip(_STOCK_BASIS, values, strict=True)
        if value is not None
    )


def inventory_table(
    session: Session,
    access: CompanyAccess,
    report: StockReport,
    filters: inventory.StockFilters,
    *,
    start: date | None,
    end: date | None,
) -> ExportTable:
    access.require("reports", "export")
    settings = companies.ensure_settings(session, access)
    unit = settings.display_unit
    basis = (
        *_stock_basis(filters),
        ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
        ("نسخهٔ تنظیمات", settings.version),
    )
    if report == "balances":
        if start is not None or end is not None:
            raise InvalidInputError(
                "use the cardex for historical inventory dates", field_name="start_date"
            )
        rows = inventory.stock_balances(session, access, filters=filters, limit=None, offset=0)
        return ExportTable(
            (*_STOCK_BASIS, "مالکیت", "مقدار موجودی", "رزرو‌شده", "موجودی قابل فروش", "ارزش"),
            (
                (
                    item.item_id,
                    item.warehouse_id,
                    item.branch_id,
                    item.lot_id,
                    item.stock_state,
                    item.ownership,
                    money(item.quantity),
                    money(item.reserved_quantity),
                    money(item.sellable_quantity),
                    display_amount(money(item.value_irr), unit),
                )
                for item in rows
            ),
            basis,
        )
    ledger = inventory.stock_cardex(
        session, access, filters=filters, start_date=start, end_date=end
    )
    return ExportTable(
        (
            "تاریخ میلادی",
            "نوع گردش",
            "جهت",
            "مقدار",
            "ارزش",
            "ماندهٔ مقدار",
            "ماندهٔ ارزش",
            *_STOCK_BASIS,
            "شناسهٔ سند",
            "شناسهٔ مدرک منبع",
            "شناسهٔ ردیف منبع",
            "شناسهٔ گردش",
        ),
        (
            (
                row.document_date,
                row.movement_kind,
                row.direction,
                money(row.quantity),
                display_amount(money(row.value_irr), unit),
                money(row.quantity_balance),
                display_amount(money(row.value_balance_irr), unit),
                row.item_id,
                row.warehouse_id,
                row.branch_id,
                row.lot_id,
                row.stock_state,
                row.journal_id,
                row.source_document_id,
                row.source_line_id,
                row.entry_id,
            )
            for row in ledger
        ),
        (*basis, ("از تاریخ میلادی", start), ("تا تاریخ میلادی", end)),
    )


def stock_watch(
    session: Session,
    access: CompanyAccess,
    filters: inventory.StockFilters,
    *,
    as_of: date,
    idle_days: int,
    expiry_days: int,
    alert: inventory.StockWatchAlert | None = None,
) -> ExportTable:
    access.require("reports", "export")
    rows = inventory.stock_watch(
        session,
        access,
        filters=filters,
        as_of=as_of,
        idle_days=idle_days,
        expiry_days=expiry_days,
        alert=alert,
        limit=None,
        offset=0,
    )
    expiry = {
        "expired": "منقضی",
        "expiring": "نزدیک انقضا",
        "dated": "دارای تاریخ",
        "unknown": "نامشخص",
    }
    return ExportTable(
        (
            *_STOCK_BASIS,
            "مقدار موجودی",
            "تاریخ انقضا",
            "آخرین ورود",
            "آخرین فروش",
            "مقدار فروش در بازه",
            "وضعیت انقضا",
            "راکد",
        ),
        (
            (
                row.item_id,
                row.warehouse_id,
                row.branch_id,
                row.lot_id,
                row.stock_state,
                money(row.quantity),
                row.expires_on,
                row.last_inbound_on,
                row.last_sale_on,
                money(row.sold_in_window),
                expiry[row.expiry_status],
                "بله" if row.idle else "خیر",
            )
            for row in rows
        ),
        (
            *_stock_basis(filters),
            ("تا تاریخ میلادی", as_of),
            ("بازهٔ رکود به روز", idle_days),
            ("بازهٔ انقضا به روز", expiry_days),
            ("فیلتر وضعیت", {"idle": "راکد", **expiry}.get(alert, "همه")),
        ),
    )


def bank_lines(
    session: Session,
    access: CompanyAccess,
    bank_account_id: uuid.UUID | None,
    *,
    status: reconciliation.Status | None,
    through_date: date | None,
) -> ExportTable:
    access.require("reconciliation", "export")
    rows = reconciliation.list_lines(
        session,
        access,
        bank_account_id=bank_account_id,
        status=status,
        through_value_date=through_date,
    )
    basis = (("شناسهٔ حساب بانکی", bank_account_id), ("وضعیت", status))
    return _bank_table(session, access, rows, (*basis, ("تا تاریخ میلادی", through_date)))


def bank_open_items(
    session: Session,
    access: CompanyAccess,
    bank_account_id: uuid.UUID,
    *,
    through_date: date | None,
) -> ExportTable:
    access.require("reconciliation", "export")
    rows = reconciliation.open_items(
        session, access, bank_account_id=bank_account_id, through_value_date=through_date
    )
    return _bank_table(
        session,
        access,
        rows,
        (("شناسهٔ حساب بانکی", bank_account_id), ("تا تاریخ میلادی", through_date)),
    )


def _bank_table(
    session: Session,
    access: CompanyAccess,
    rows: list[reconciliation.LineRecord],
    basis: tuple[tuple[str, object], ...],
) -> ExportTable:
    unit = companies.ensure_settings(session, access).display_unit
    return ExportTable(
        (
            "تاریخ میلادی",
            "مرجع بانکی",
            "شرح",
            "وضعیت",
            "مبلغ",
            "مبلغ تطبیق‌شده",
            "مبلغ باقی‌مانده",
            "شناسهٔ حساب بانکی",
            "شناسهٔ شعبه",
            "شناسهٔ ردیف",
            "شناسهٔ فایل منبع",
            "نسخهٔ منبع",
            "ردیف منبع",
        ),
        (
            (
                row.value_date,
                row.external_id,
                row.description,
                row.status,
                display_amount(row.amount_irr, unit),
                display_amount(row.matched_irr, unit),
                display_amount(row.remaining_irr, unit),
                row.bank_account_id,
                row.branch_id,
                row.id,
                row.source_workbook_id,
                row.source_workbook_version,
                row.source_row,
            )
            for row in rows
        ),
        (*basis, ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال")),
    )


def payroll_agreements(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
) -> ExportTable:
    access.require("payroll", "export")
    rows = personnel.agreements(session, access, employee_id, limit=None)
    unit = companies.ensure_settings(session, access).display_unit
    return ExportTable(
        (
            "نسخه",
            "مرجع",
            "تاریخ امضا",
            "شروع اعتبار",
            "پایان اعتبار",
            "عنوان شغل",
            "محل کار",
            "مبنای مزد",
            "مزد پایه",
            "مزایای ثابت ۳۰ روز",
            "دقایق مبنای مزد روزانه",
            "شرایط کار",
            "شرایط تکمیلی",
            "مدرک",
            "شناسهٔ شعبه",
            "شناسهٔ ثبت‌کننده",
            "زمان ثبت",
        ),
        (
            (
                row.version,
                row.reference,
                row.signed_on,
                row.effective_from,
                row.effective_through,
                row.job_title,
                row.workplace,
                _WAGE_BASIS[row.wage_basis],
                display_amount(money(row.base_wage_irr), unit),
                (display_amount(money(row.fixed_benefits_irr), unit)
                 if row.fixed_benefits_irr is not None else None),
                row.wage_day_minutes,
                row.working_terms,
                row.additional_terms,
                row.evidence,
                row.branch_id,
                row.created_by,
                row.created_at,
            )
            for row in rows
        ),
        (("شناسهٔ پرسنل", employee_id), ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال")),
    )


def payroll_attendance(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    start: date,
    end: date,
) -> ExportTable:
    access.require("payroll", "export")
    rows = personnel.attendance(session, access, employee_id, start, end, limit=None)
    return ExportTable(
        (
            "تاریخ کار",
            "نسخه",
            "نسخهٔ قرارداد",
            "کارکرد عادی",
            "اضافه‌کار",
            "مرخصی با حقوق",
            "مرخصی بدون حقوق",
            "مدرک",
            "شناسهٔ ثبت‌کننده",
            "زمان ثبت",
        ),
        (
            (
                row.work_date,
                row.version,
                row.agreement_version,
                row.regular_minutes,
                row.overtime_minutes,
                row.paid_leave_minutes,
                row.unpaid_leave_minutes,
                row.evidence,
                row.created_by,
                row.created_at,
            )
            for row in rows
        ),
        (
            ("شناسهٔ پرسنل", employee_id),
            ("از تاریخ میلادی", start),
            ("تا تاریخ میلادی", end),
            ("واحد کارکرد", "دقیقه"),
        ),
    )


def payroll_payments(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
) -> ExportTable:
    access.require("payroll", "export")
    records = payments.list_payments(
        session, access, employee_id, year, month, offset=0, limit=None
    )
    return ExportTable(
        (
            "تاریخ میلادی",
            "مرجع",
            "مبلغ ریال",
            "وضعیت",
            "نسخهٔ سند",
            "اثر انگشت نسخه",
            "شناسهٔ سند",
            "شناسهٔ پرداخت",
            "شناسهٔ حساب پرداخت",
        ),
        (
            (
                row.payment.payment_date,
                row.payment.reference,
                money(row.payment.amount_irr),
                "ثبت قطعی" if row.journal.journal.posted_at else "پیش‌نویس",
                row.journal.version,
                row.journal.digest,
                row.journal.id,
                row.payment.id,
                row.payment.instrument_id,
            )
            for row in records
        ),
        (
            ("شناسهٔ پرسنل", employee_id),
            ("سال مالی", year),
            ("ماه مالی", month),
            ("واحد مبلغ", "ریال"),
        ),
    )


def fiscal_months(session: Session, access: CompanyAccess, year: int) -> ExportTable:
    rows = periods.month_rows(session, access, year=year, permission="export")
    return ExportTable(
        ("ماه مالی", "از تاریخ میلادی", "تا تاریخ میلادی", "وضعیت", "نسخه"),
        (
            (
                row.month,
                row.start_date,
                row.end_date,
                "بسته" if row.is_closed else "باز",
                row.version,
            )
            for row in rows
        ),
        (("سال مالی", year),),
    )


def fiscal_month_history(
    session: Session, access: CompanyAccess, year: int, month: int
) -> ExportTable:
    rows = periods.month_history(session, access, year=year, month=month, permission="export")
    actions = {"create": "ایجاد", "close": "بستن", "reopen": "بازگشایی"}
    return ExportTable(
        ("زمان", "اقدام", "نسخه", "عامل", "دلیل"),
        (
            (
                row.created_at,
                actions.get(row.action, row.action),
                row.version,
                row.actor_name,
                row.reason,
            )
            for row in rows
        ),
        (("سال مالی", year), ("ماه مالی", month)),
    )
