"""Accounting workbook from an approved, immutable period-close journal manifest."""

from __future__ import annotations

from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import jalali
from didban.errors import ConflictError, InvalidInputError
from didban.ledger import period_close_packages
from didban.ledger.fiscal_carryforward import branch_at
from didban.ledger.journal_inputs import money
from didban.workbooks import workbook
from didban.workbooks.exports import ExportTable, xlsx

_COLUMNS = (
    "شماره سند", "تاریخ سند", "ردیف سند", "کد حساب", "عنوان حساب",
    "شرح", "بدهکار به ریال", "بستانکار به ریال", "شعبه", "شناسه سند",
    "نسخهٔ سند", "اثر انگشت سند", "شناسهٔ سند مرجع", "نوع ثبت",
)
_CATEGORIES = {
    "opening": "افتتاحیه", "closing": "اختتامیه", "activity": "عملیات",
    "adjustment": "تعدیل و اصلاح",
}
_FILING_COLUMNS = (
    ("ردیف",),
    ("تاریخ",),
    ("کدحسابکل", "کدکل"),
    ("عنوانحسابکل", "حسابکل", "عنوانکل"),
    ("کدحسابمعین", "کدمعین"),
    ("عنوانحسابمعین", "حسابمعین", "عنوانمعین"),
    ("شرح",),
    ("مبلغبدهکار(ریال)", "بدهکار(ریال)", "بدهکار"),
    ("مبلغبستانکار(ریال)", "بستانکار(ریال)", "بستانکار"),
)
_HEADER_CHARACTERS = str.maketrans({"ك": "ک", "ي": "ی", "\u200c": "", " ": "", "\xa0": ""})
_EXCEL_EXACT_INTEGER = 999_999_999_999_999
_EXCEL_MAX_DATA_ROWS = 1_048_575
_MAX_DESCRIPTION = 255


def accounting_workbook(
    session: Session, access: CompanyAccess, year: int, version: int,
) -> bytes:
    with period_close_packages.approved_book_rows(
        session, access, year, version
    ) as (package, rows):
        table = ExportTable(
            _COLUMNS,
            (
                (
                    journal.number, revision.document_date, line.position, line.account_code,
                    line.account_title, line.description or revision.description,
                    money(line.amount_irr) if line.side == "debit" else "0",
                    money(line.amount_irr) if line.side == "credit" else "0",
                    branch_at(revision, line.position), journal.id, revision.version,
                    revision.digest,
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
        return xlsx(table)


def _filing_template(content: bytes) -> tuple[str, tuple[str, ...]]:
    with workbook.open_workbook(content) as book:
        if len(book.worksheets) != 1:
            raise InvalidInputError(
                "select the blank nine-column filing template", field_name="file",
            )
        sheet = book.worksheets[0]
        if (sheet.max_row or 0) > workbook.MAX_ROWS:
            raise InvalidInputError("select a blank filing template", field_name="file")
        columns = len(_FILING_COLUMNS)
        headers = next(sheet.iter_rows(max_row=1, max_col=columns + 1, values_only=True), ())
        if (
            len(headers) != columns + 1 or headers[-1] is not None
            or any(
                not isinstance(value, str) or value.translate(_HEADER_CHARACTERS) not in names
                for value, names in zip(headers[:columns], _FILING_COLUMNS, strict=True)
            )
            or any(value is not None for row in sheet.iter_rows(
                min_row=2, max_row=sheet.max_row or 2, max_col=columns + 1, values_only=True,
            ) for value in row)
        ):
            raise InvalidInputError(
                "select the blank nine-column filing template", field_name="file",
            )
        return sheet.title, headers[:columns]


def filing_workbook(
    session: Session, access: CompanyAccess, year: int, version: int,
    template: bytes, start: date | None, end: date | None,
) -> bytes:
    with period_close_packages.approved_book_rows(
        session, access, year, version
    ) as (package, entries):
        year_start = date.fromisoformat(package.snapshot["start_date"])
        year_end = date.fromisoformat(package.snapshot["end_date"])
        start, end = start or year_start, end or year_end
        if not year_start <= start <= end <= year_end:
            raise InvalidInputError(
                "select dates inside the approved fiscal year", field_name="start_date",
            )
        titles = package.snapshot.get("general_account_titles")
        if titles is None:
            raise ConflictError("approve a package with frozen general account titles")
        sheet_name, headers = _filing_template(template)
        book = Workbook(write_only=True)
        sheet = book.create_sheet(sheet_name)
        sheet.sheet_view.rightToLeft = True
        sheet.append(headers)
        ordinal, count, previous = 0, 0, None
        for journal, revision, _, line in entries:
            if not start <= revision.document_date <= end:
                continue
            if previous != journal.id:
                ordinal += 1
                previous = journal.id
            count += 1
            if count > _EXCEL_MAX_DATA_ROWS:
                raise InvalidInputError("export a shorter filing interval", field_name="end_date")
            descr = revision.description
            general = line.account_code[:-2]
            if general not in titles:
                general = line.account_code[:-3]
            amount = int(line.amount_irr)
            if general not in titles:
                raise ConflictError("the approved chart lacks a general account title")
            if len(descr) > _MAX_DESCRIPTION or amount > _EXCEL_EXACT_INTEGER:
                raise InvalidInputError(
                    "a journal description or amount exceeds the filing workbook limits",
                    field_name="version",
                )
            day = jalali.from_gregorian(revision.document_date).isoformat().replace("-", "/")
            row = [ordinal]
            for value in (
                day, general, titles[general], line.account_code, line.account_title, descr,
            ):
                cell = WriteOnlyCell(sheet, value=value)
                cell.data_type = "s"
                row.append(cell)
            row.extend((amount, 0) if line.side == "debit" else (0, amount))
            sheet.append(row)
        data = BytesIO()
        book.save(data)
        return data.getvalue()
