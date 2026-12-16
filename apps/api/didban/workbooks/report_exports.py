"""Render standard reports using the same rows and evidence as the JSON response."""

from __future__ import annotations

import csv
from io import StringIO

from didban.reporting.standard import TITLES, Report
from didban.workbooks.exports import ExportTable, display_amount


def table_for(report: Report) -> ExportTable:
    unit = report.basis.display_unit
    has_intervals = any(
        row.interval_end_date is not None for section in report.sections for row in section.rows
    )

    def amount(raw: str | None) -> str | None:
        return display_amount(raw, unit) if raw is not None else None

    return ExportTable(
        (
            "بخش",
            "عنوان",
            *report.columns,
            "مرجع",
            "تاریخ میلادی",
            "وضعیت",
            "شناسهٔ حساب",
            "شناسهٔ سند",
            "نسخهٔ سند",
            "شناسهٔ منبع",
            "شناسهٔ شعبه",
            *(("پایان بازهٔ زمانی",) if has_intervals else ()),
        ),
        tuple(
            (
                section.label,
                row.label,
                amount(row.opening_irr),
                amount(row.change_irr),
                amount(row.closing_irr),
                row.reference,
                row.document_date,
                row.status,
                row.account_id,
                row.journal_id,
                row.journal_version,
                row.source_id,
                row.branch_id,
                *((row.interval_end_date,) if has_intervals else ()),
            )
            for section in report.sections
            for row in section.rows
        ),
        basis=tuple(
            (name, value)
            for name, value in (
                ("سال مالی", report.basis.fiscal_year),
                ("از تاریخ میلادی", report.basis.start_date),
                ("تا تاریخ میلادی", report.basis.end_date),
                ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
                ("نسخهٔ تنظیمات", report.basis.settings_version),
                ("نسخهٔ سیاست دفتر کل", report.basis.policy_version),
                ("نسخهٔ سیاست گزارش", report.policy_version),
                ("زمان محاسبه به وقت هماهنگ جهانی", report.basis.calculated_at),
                ("شناسهٔ شعبه", report.basis.branch_id),
                ("اثر انگشت نسخه", report.source_version),
                ("محدودیت‌های گزارش", "، ".join(item.description for item in report.coverage)),
                *(
                    (
                        f"منبع {item.title}",
                        f"{TITLES[item.kind]}، {'، '.join(item.columns)}، {item.source_version}",
                    )
                    for item in report.widget_sources
                ),
            )
            if value is not None and value != ""
        ),
    )


def csv_bytes(table: ExportTable) -> bytes:
    def cell(value: object, *, amount: bool = False) -> str:
        text = "" if value is None else str(value)
        if not amount and text.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + text
        return text

    target = StringIO(newline="")
    writer = csv.writer(target, quoting=csv.QUOTE_ALL)
    writer.writerow([cell(value) for value in table.columns])
    amount_indices = range(2, 5)
    for row in table.rows:
        writer.writerow(
            [cell(value, amount=index in amount_indices) for index, value in enumerate(row)]
        )
    writer.writerow(())
    for name, value in table.basis:
        writer.writerow([cell(name), cell(value)])
    return target.getvalue().encode("utf-8-sig")
