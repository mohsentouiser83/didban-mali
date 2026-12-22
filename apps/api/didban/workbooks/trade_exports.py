"""Exports backed by the authorized trade table queries."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import replace
from typing import Literal

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import service as companies
from didban.ledger import journals
from didban.ledger.journal_inputs import money
from didban.trade import documents, orders
from didban.workbooks.exports import ExportTable, display_amount

Status = Literal["draft", "approved", "posted", "withdrawn"]
_STATUS = {"draft": "پیش‌نویس", "approved": "تأیید‌شده", "posted": "ثبت قطعی", "withdrawn": "مسترد"}


def _context(
    session: Session,
    access: CompanyAccess,
    rows: Iterable[tuple[object, ...]],
    columns: tuple[str, ...],
    *,
    display_unit: str,
) -> ExportTable:
    settings = companies.ensure_settings(session, access)
    return ExportTable(
        columns,
        rows,
        (
            ("واحد مبلغ", "تومان" if display_unit == "IRT" else "ریال"),
            ("نسخهٔ تنظیمات", settings.version),
        ),
    )


def order_list(session: Session, access: CompanyAccess, kind: orders.OrderKind) -> ExportTable:
    access.require("reports", "export")
    unit = companies.ensure_settings(session, access).display_unit
    records = orders.list_orders(session, access, kind=kind, limit=None, offset=0)
    return _context(
        session,
        access,
        (
            (
                record.order_date,
                record.counterparty_name,
                _STATUS.get(record.status, record.status),
                display_amount(record.subtotal_irr, unit),
                record.version,
                record.id,
                record.branch_id,
                record.number,
            )
            for record in records
        ),
        (
            "تاریخ میلادی",
            "طرف حساب",
            "وضعیت",
            "جمع سفارش",
            "نسخه",
            "شناسهٔ سفارش",
            "شناسهٔ شعبه",
            "شماره سفارش",
        ),
        display_unit=unit,
    )


def order_lines(
    session: Session,
    access: CompanyAccess,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
) -> ExportTable:
    access.require("reports", "export")
    record = orders.order_detail(session, access, kind=kind, order_id=order_id)
    unit = companies.ensure_settings(session, access).display_unit
    return _context(
        session,
        access,
        (
            (
                row.position,
                row.item_name,
                row.unit,
                row.quantity,
                display_amount(row.unit_price_irr, unit),
                display_amount(row.subtotal_irr, unit),
                row.id,
                row.item_id,
            )
            for row in record.lines
        ),
        (
            "ردیف",
            "کالا",
            "واحد",
            "مقدار",
            "قیمت واحد",
            "مبلغ",
            "شناسهٔ ردیف",
            "شناسهٔ کالا",
        ),
        display_unit=unit,
    )


def document_list(
    session: Session,
    access: CompanyAccess,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    warehouse_id: uuid.UUID | None,
) -> ExportTable:
    access.require("reports", "export")
    records = documents.list_documents(
        session,
        access,
        kind=kind,
        order_id=order_id,
        document_type=document_type,
        limit=None,
        offset=0,
        warehouse_id=warehouse_id,
    )
    return ExportTable(
        ("تاریخ میلادی", "انبار", "وضعیت", "نسخه", "شناسهٔ مدرک", "شناسهٔ شعبه", "شماره مدرک"),
        (
            (
                row.document_date,
                row.warehouse_name,
                _STATUS.get(row.status, row.status),
                row.version,
                row.id,
                row.branch_id,
                row.number,
            )
            for row in records
        ),
        basis=(("شناسهٔ سفارش", order_id), ("شناسهٔ انبار", warehouse_id)),
    )


def document_lines(
    session: Session,
    access: CompanyAccess,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    document_id: uuid.UUID,
) -> ExportTable:
    access.require("reports", "export")
    record = documents.document_detail(
        session,
        access,
        kind=kind,
        order_id=order_id,
        document_type=document_type,
        document_id=document_id,
    )
    unit = companies.ensure_settings(session, access).display_unit
    table = _context(
        session,
        access,
        (
            (
                row.position,
                row.item_name,
                row.unit,
                row.quantity,
                display_amount(row.unit_price_irr, unit)
                if row.unit_price_irr is not None
                else None,
                row.unit_price_currency,
                record.currency_code,
                row.id,
                row.order_line_id,
                row.lot_id,
            )
            for row in record.lines
        ),
        (
            "ردیف",
            "کالا",
            "واحد",
            "مقدار",
            "قیمت واحد",
            "قیمت ارزی",
            "ارز",
            "شناسهٔ ردیف",
            "شناسهٔ ردیف سفارش",
            "شناسهٔ بچ",
        ),
        display_unit=unit,
    )
    return replace(table, basis=(*table.basis, ("شناسهٔ مدرک", record.id), ("نسخه", record.version)))


def document_matches(
    session: Session,
    access: CompanyAccess,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    document_id: uuid.UUID,
) -> ExportTable:
    access.require("reports", "export")
    record = documents.document_detail(
        session,
        access,
        kind=kind,
        order_id=order_id,
        document_type=document_type,
        document_id=document_id,
    )
    return ExportTable(
        (
            "ردیف",
            "کالا",
            "شناسهٔ ردیف",
            "شناسهٔ مدرک مرتبط",
            "شناسهٔ ردیف مرتبط",
            "مقدار",
        ),
        (
            (
                line.position,
                line.item_name,
                line.id,
                match.document_id,
                match.document_line_id,
                match.quantity,
            )
            for line in record.lines
            for match in line.matches
        ),
        (("شناسهٔ مدرک", record.id), ("نسخه", record.version)),
    )


def journal_lines(
    session: Session,
    access: CompanyAccess,
    journal_id: uuid.UUID,
    version: int | None,
) -> ExportTable:
    access.require("journals", "export")
    record = journals.journal_detail(session, access, journal_id, version=version)
    if record.revision.is_confidential:
        access.require("payroll", "export")
    unit = record.revision.display_unit
    return ExportTable(
        ("ردیف", "کد حساب", "عنوان حساب", "جهت", "مبلغ", "شرح", "شناسهٔ حساب", "بخش سند"),
        (
            (
                line.position,
                line.account_code,
                line.account_title,
                "بدهکار" if line.side == "debit" else "بستانکار",
                display_amount(money(line.amount_irr), unit),
                line.description,
                line.account_id,
                "جایگزین" if line.is_replacement else "اصلی",
            )
            for line in (*record.lines, *record.replacement_lines)
        ),
        basis=(
            ("شناسهٔ سند", record.journal.id),
            ("نسخهٔ سند", record.revision.version),
            ("اثر انگشت نسخه", record.revision.digest),
            ("نسخهٔ سیاست", record.revision.policy_version),
            ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
        ),
    )
