"""Export the complete authorized collections review in Persian."""

from __future__ import annotations

from didban.reporting.collection_review import Review, Row
from didban.workbooks.exports import ExportTable, display_amount

_PRIORITY = {
    "verify_elapsed_promise": "بررسی قول پرداخت گذشته",
    "overdue": "گذشته از سررسید",
    "due_today": "سررسید امروز",
    "clarify_due_date": "روشن‌کردن سررسید",
    "scheduled": "سررسید آتی",
}


def _row(row: Row, unit: str) -> tuple[object, ...]:
    item, evidence = row.item, row.payment_evidence
    amount = evidence.promised_amount if evidence else None
    currency = evidence.currency_code if evidence else None
    return (
        item.invoice_reference, item.counterparty_name, item.due_date,
        display_amount(item.open_irr, unit), _PRIORITY[row.priority],
        row.approved_timing.expected_date,
        evidence.promised_on if evidence else None,
        display_amount(amount, unit) if amount is not None and currency == "IRR" else amount,
        ("تومان" if unit == "IRT" else "ریال") if currency == "IRR" else currency,
        item.invoice_id,
    )


def table(review: Review, unit: str) -> ExportTable:
    return ExportTable(
        (
            "شمارهٔ فاکتور", "مشتری", "سررسید", "ماندهٔ مطالبات", "اولویت",
            "تاریخ برآورد وصول", "تاریخ قول پرداخت", "مبلغ قول پرداخت", "واحد قول", "شناسهٔ فاکتور",
        ),
        (_row(row, unit) for row in review.rows),
        (
            ("تا تاریخ میلادی", review.as_of),
            ("اثر انگشت نسخه", review.source_version),
            ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
            ("ماندهٔ مطالبات", display_amount(review.total_open_irr, unit)),
            (
                "مبنای تاریخ",
                "برآورد وصول از سابقهٔ دریافت محاسبه شده است. قول پرداخت جدا درج می‌شود.",
            ),
        ),
    )
