"""Export authorized check registers and as-of receivables and payables."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import service as companies
from didban.settlement import service as settlements
from didban.treasury import checks
from didban.workbooks.exports import ExportTable, display_amount

_DIRECTIONS = {"receipt": "دریافت", "payment": "پرداخت"}
_CHECK_STATUSES: dict[checks.Status, str] = {
    "registered": "ثبت اولیه",
    "outstanding": "در جریان",
    "presented": "واگذار شده",
    "cleared": "وصول شده",
    "returned": "برگشتی",
    "cancelled": "باطل‌شده",
}


def check_register(
    session: Session,
    access: CompanyAccess,
    *,
    due_from: date | None,
    due_through: date | None,
    direction: checks.Direction | None,
) -> ExportTable:
    access.require("treasury", "export")
    rows = checks.list_checks(
        session,
        access,
        due_from=due_from,
        due_through=due_through,
        direction=direction,
        offset=0,
        limit=None,
    )
    unit = companies.ensure_settings(session, access).display_unit
    return ExportTable(
        (
            "شناسهٔ چک",
            "مرجع",
            "جهت",
            "تاریخ صدور",
            "سررسید",
            "وضعیت",
            "مبلغ",
            "شناسهٔ طرف حساب",
            "شناسهٔ شعبه",
            "شناسهٔ دسته‌چک",
            "شمارهٔ برگ",
            "شناسهٔ چک قبلی",
            "شناسهٔ تسویه",
            "شناسهٔ واگذاری",
            "شناسهٔ وصول",
            "مدرک",
            "دلیل ابطال",
            "شماره داخلی چک",
        ),
        (
            (
                row.id,
                row.reference,
                _DIRECTIONS[row.direction],
                row.instrument_date,
                row.due_date,
                _CHECK_STATUSES[row.status],
                display_amount(row.amount_irr, unit),
                row.counterparty_id,
                row.branch_id,
                row.checkbook_id,
                str(row.leaf_number) if row.leaf_number is not None else None,
                row.replaces_check_id,
                row.settlement_id,
                row.presentment_id,
                row.clearance_id,
                row.evidence,
                row.cancellation_reason,
                row.number,
            )
            for row in rows
        ),
        (
            ("جهت", _DIRECTIONS[direction] if direction else None),
            ("سررسید از تاریخ میلادی", due_from),
            ("سررسید تا تاریخ میلادی", due_through),
            ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
        ),
    )


def checkbooks(session: Session, access: CompanyAccess) -> ExportTable:
    access.require("treasury", "export")
    rows = checks.list_checkbooks(session, access)
    return ExportTable(
        (
            "مرجع",
            "اولین برگ",
            "آخرین برگ",
            "شناسهٔ دسته‌چک",
            "شناسهٔ حساب بانکی",
            "شناسهٔ شعبه",
            "زمان ثبت",
        ),
        (
            (
                row.reference,
                str(row.first_leaf),
                str(row.last_leaf),
                row.id,
                row.bank_account_id,
                row.branch_id,
                row.created_at,
            )
            for row in rows
        ),
    )


def settlement_open_items(
    session: Session,
    access: CompanyAccess,
    *,
    direction: settlements.Direction,
    as_of: date,
    counterparty_id: uuid.UUID | None,
) -> ExportTable:
    access.require("settlements", "export")
    rows = settlements.open_items(
        session,
        access,
        direction=direction,
        as_of=as_of,
        counterparty_id=counterparty_id,
    )
    unit = companies.ensure_settings(session, access).display_unit
    return ExportTable(
        (
            "شناسهٔ صورت‌حساب",
            "طرف حساب",
            "مرجع",
            "تاریخ صورت‌حساب",
            "سررسید",
            "مبلغ",
            "مبلغ تسویه",
            "مبلغ اصلاح‌شده",
            "مبلغ باقی‌مانده",
            "روز‌های تأخیر",
            "طبقهٔ سنی",
            "ارز",
            "مبلغ ارزی",
            "ماندهٔ ارزی",
            "نرخ دفتری ارز به ریال",
            "شناسهٔ سفارش",
            "شناسهٔ طرف حساب",
        ),
        (
            (
                row.invoice_id,
                row.counterparty_name,
                row.invoice_reference,
                row.invoice_date,
                row.due_date,
                display_amount(row.amount_irr, unit),
                display_amount(row.settled_irr, unit),
                display_amount(row.credited_irr, unit),
                display_amount(row.open_irr, unit),
                row.days_overdue,
                row.aging_bucket,
                row.currency_code,
                row.original_amount,
                row.open_original_amount,
                row.carrying_rate_irr,
                row.order_id,
                row.counterparty_id,
            )
            for row in rows
        ),
        (
            ("جهت", _DIRECTIONS[direction]),
            ("تا تاریخ میلادی", as_of),
            ("شناسهٔ طرف حساب", counterparty_id),
            ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
        ),
    )
