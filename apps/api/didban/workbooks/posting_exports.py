"""Table exports of the same evidence shown in trade posting reviews."""

from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Literal

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import service as companies
from didban.company.service import DisplayUnit
from didban.errors import ConflictError, NotFoundError
from didban.trade import (
    documents,
    invoice_posting,
    orders,
    receipt_posting,
    sales_dispatch_posting,
    sales_invoice_posting,
)
from didban.workbooks.exports import ExportTable, display_amount

Section = Literal["lines", "entries", "matches", "layers"]
_Invoice = invoice_posting.PostingRecord | sales_invoice_posting.PostingRecord
_Dispatch = sales_dispatch_posting.PostingRecord
_Posting = _Invoice | _Dispatch | receipt_posting.PostingRecord
_LINES = ("ردیف", "شناسهٔ ردیف", "کالا", "واحد", "مقدار")
_MATCHES = ("ردیف", "شناسهٔ ردیف", "شناسهٔ مدرک مرتبط", "شناسهٔ ردیف مرتبط", "مقدار")


def _read_posting(
    session: Session,
    access: CompanyAccess,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    document_id: uuid.UUID,
) -> _Posting | None:
    if kind == "purchase" and document_type == "movement":
        return receipt_posting.get_posting(
            session, access, order_id=order_id, receipt_id=document_id
        )
    if kind == "purchase":
        return invoice_posting.get_posting(
            session, access, order_id=order_id, invoice_id=document_id
        )
    if document_type == "movement":
        return sales_dispatch_posting.get_posting(
            session, access, order_id=order_id, dispatch_id=document_id
        )
    return sales_invoice_posting.get_posting(
        session, access, order_id=order_id, invoice_id=document_id
    )


def _lines(record: _Posting, unit: DisplayUnit) -> ExportTable:
    if isinstance(record, receipt_posting.PostingRecord):
        amounts = ("ارزش",)
        rows = (
            (line["receipt_line_id"], line, display_amount(line["value_irr"], unit))
            for line in record.lines
        )
    elif isinstance(record, sales_dispatch_posting.PostingRecord):
        amounts = ("درآمد", "بها")
        rows = (
            (
                line["dispatch_line_id"],
                line,
                display_amount(line["revenue_irr"], unit),
                display_amount(line["cost_irr"], unit),
            )
            for line in record.lines
        )
    else:
        amounts = ("مبلغ خالص",)
        rows = (
            (line["invoice_line_id"], line, display_amount(line["net_irr"], unit))
            for line in record.lines
        )
    return ExportTable(
        (*_LINES, *amounts),
        (
            (number, uuid.UUID(line_id), line["item_name"], line["unit"], line["quantity"], *values)
            for number, (line_id, line, *values) in enumerate(rows, 1)
        ),
    )


def _invoice_matches(record: _Invoice, unit: DisplayUnit) -> ExportTable:
    if isinstance(record, invoice_posting.PostingRecord):
        rows = (
            (
                number,
                line["invoice_line_id"],
                match["receipt_id"],
                match["receipt_line_id"],
                match["quantity"],
                match["cleared_irr"],
            )
            for number, line in enumerate(record.lines, 1)
            for match in line["matches"]
        )
    else:
        rows = (
            (
                number,
                line["invoice_line_id"],
                match["dispatch_id"],
                match["dispatch_line_id"],
                match["quantity"],
                match["cleared_irr"],
            )
            for number, line in enumerate(record.lines, 1)
            for match in line["matches"]
        )
    return ExportTable(
        (*_MATCHES, "مبلغ تسویهٔ تطبیق"),
        (
            (
                number,
                uuid.UUID(line_id),
                uuid.UUID(source),
                uuid.UUID(source_line),
                quantity,
                display_amount(cleared, unit),
            )
            for number, line_id, source, source_line, quantity, cleared in rows
        ),
    )


def _section(record: _Posting, section: Section, unit: DisplayUnit) -> ExportTable:
    if section == "lines":
        return _lines(record, unit)
    if section == "entries":
        sides = {"debit": "بدهکار", "credit": "بستانکار"}
        return ExportTable(
            ("ردیف", "کد حساب", "عنوان حساب", "ماهیت", "مبلغ"),
            (
                (
                    number,
                    entry.account_code,
                    entry.account_title,
                    sides[entry.side],
                    display_amount(entry.amount_irr, unit),
                )
                for number, entry in enumerate(record.entries, 1)
            ),
        )
    if section == "layers" and isinstance(record, sales_dispatch_posting.PostingRecord):
        return ExportTable(
            ("ردیف", "شناسهٔ ردیف", "تاریخ دریافت میلادی", "مقدار", "بها"),
            (
                (
                    number,
                    uuid.UUID(line["dispatch_line_id"]),
                    layer["received_on"],
                    layer["quantity"],
                    display_amount(layer["cost_irr"], unit),
                )
                for number, line in enumerate(record.lines, 1)
                for layer in line["layers"]
            ),
        )
    if section == "matches" and isinstance(record, sales_dispatch_posting.PostingRecord):
        return ExportTable(
            (*_MATCHES, "مبلغ رفع تعهد"),
            (
                (
                    number,
                    uuid.UUID(line["dispatch_line_id"]),
                    uuid.UUID(match["invoice_id"]),
                    uuid.UUID(match["invoice_line_id"]),
                    match["quantity"],
                    display_amount(match["relieved_irr"], unit),
                )
                for number, line in enumerate(record.lines, 1)
                for match in line.get("invoice_matches", [])
            ),
        )
    if section == "matches" and isinstance(
        record, (invoice_posting.PostingRecord, sales_invoice_posting.PostingRecord)
    ):
        return _invoice_matches(record, unit)
    raise NotFoundError("posting review does not contain this table")


def posting_table(
    session: Session,
    access: CompanyAccess,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    document_id: uuid.UUID,
    section: Section,
    *,
    version: int | None,
    digest: str | None,
) -> ExportTable:
    access.require("reports", "export")
    access.require("journals", "export")
    record = _read_posting(session, access, kind, order_id, document_type, document_id)
    if record is None:
        raise NotFoundError("posting review not found")
    if version is not None and version != record.version:
        raise ConflictError("posting review version changed", field_name="version")
    if digest is not None and digest != record.digest:
        raise ConflictError("posting review digest changed", field_name="digest")
    unit = companies.ensure_settings(session, access).display_unit
    table = _section(record, section, unit)
    return replace(
        table,
        basis=(
            ("شناسهٔ مدرک", document_id),
            ("شماره مدرک", record.number),
            ("شناسهٔ سند", record.journal_id),
            ("شمارهٔ سند", record.journal_number),
            ("نسخهٔ سند", record.version),
            ("اثر انگشت نسخه", record.digest),
            ("وضعیت", "ثبت قطعی" if record.posted_at else "پیش‌نویس"),
            ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
        ),
    )
