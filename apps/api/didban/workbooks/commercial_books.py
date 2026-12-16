"""Accounting workbook from an approved, immutable period-close journal manifest."""

from __future__ import annotations

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.ledger import period_close_packages
from didban.ledger.journal_inputs import money
from didban.workbooks.exports import ExportTable

_COLUMNS = (
    "شماره سند", "تاریخ سند", "ردیف سند", "کد حساب", "عنوان حساب",
    "شرح", "بدهکار به ریال", "بستانکار به ریال", "شعبه", "شناسه سند",
    "نسخهٔ سند", "اثر انگشت سند", "شناسهٔ سند مرجع", "نوع ثبت",
)
_CATEGORIES = {
    "opening": "افتتاحیه", "closing": "اختتامیه", "activity": "عملیات",
    "adjustment": "تعدیل و اصلاح",
}


def accounting_basis(
    session: Session, access: CompanyAccess, year: int, version: int,
) -> ExportTable:
    package, rows = period_close_packages.approved_book_rows(session, access, year, version)
    return ExportTable(
        _COLUMNS,
        (
            (
                journal.number, revision.document_date, line.position, line.account_code,
                line.account_title, line.description or revision.description,
                money(line.amount_irr) if line.side == "debit" else "0",
                money(line.amount_irr) if line.side == "credit" else "0",
                revision.branch_id, journal.id, revision.version, revision.digest,
                journal.reverses_id or journal.replaces_id, _CATEGORIES[category],
            )
            for journal, revision, category, line in rows
        ),
        (
            ("کاربرد", "مبنای حسابداری دفاتر تجاری"),
            ("سال مالی", year),
            ("نسخهٔ بستهٔ پایان دوره", version),
            ("اثر انگشت بسته", package.digest),
            ("اثر انگشت فهرست اسناد", package.snapshot["journal_manifest_digest"]),
            ("از تاریخ", package.snapshot["start_date"]),
            ("تا تاریخ", package.snapshot["end_date"]),
        ),
    )
