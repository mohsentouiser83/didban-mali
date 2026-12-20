"""Export scoped commercial profitability and receivables from one source version."""

# ruff: noqa: RUF001 - intentional Persian localization

from __future__ import annotations

from didban.ledger.journal_inputs import money
from didban.reporting.idle_stock import Report as IdleStock
from didban.reporting.profitability import Group, Report
from didban.workbooks.exports import ExportTable, display_amount

_GROUPS = {"item": "کالا", "customer": "مشتری", "channel": "کانال فروش"}
_COVERAGE = {
    "branch_scope": "محدود به شعبه‌های مجاز",
    "branch_filter": "محدود به شعبهٔ انتخابی",
    "confidential_scope": "محدود به اسناد مجاز",
    "missing_period": "دورهٔ مالی بخشی از بازه ثبت نشده است",
    "initial_delivery_cost_basis": "بهای اولیهٔ تحویل بر مبنای مصرف موجودی",
    "embedded_discounts_in_recorded_prices": "تخفیف مستتر در قیمت فروش",
    "booked_discounts_account_60103": "تخفیف مستقل ثبت‌شده در حساب 60103",
    "some_delivery_evidence_unavailable": "شواهد بخشی از تحویل‌ها در دسترس نیست",
    "gross_margin_excludes_operating_fees": "مبنای سود ناخالص پیش از هزینه‌های عملیاتی",
    "unallocated_sales_returns": "بخشی از برگشت‌ها فاقد تخصیص قابل تطبیق است",
    "unassigned_sales_channels": "کانال فروش بخشی از سفارش‌ها ثبت نشده است",
    "collection_scope_unavailable": "دسترسی به ماندهٔ مطالبات وجود ندارد",
    "collection_due_dates_unavailable": "سررسید بخشی از مطالبات ثبت نشده است",
}


def _show(value: str | None, unit: str) -> str | None:
    return display_amount(value, unit) if value is not None else None


def _row(group: Group, unit: str, customer: bool) -> tuple[object, ...]:
    amounts = (
        group.name,
        group.id,
        _show(group.net_revenue_irr, unit),
        _show(group.net_cost_irr, unit),
        _show(group.gross_profit_irr, unit),
    )
    if not customer:
        return amounts
    collection = group.collection
    return (
        *amounts,
        *(
            (
                _show(collection.open_irr, unit),
                _show(collection.overdue_irr, unit),
                _show(collection.undated_irr, unit),
            )
            if collection
            else (None, None, None)
        ),
    )


def profitability_table(report: Report, unit: str) -> ExportTable:
    period = report.period
    columns = ("گروه", "شناسهٔ گروه", "درآمد خالص فروش", "بهای خالص فروش", "سود ناخالص")
    customer = report.by == "customer"
    if customer:
        columns += ("ماندهٔ مطالبات", "مطالبات گذشته از سررسید", "مطالبات بدون سررسید")
    return ExportTable(
        columns,
        (_row(group, unit, customer) for group in report.groups),
        (
            ("گروه‌بندی", _GROUPS[report.by]),
            ("از تاریخ میلادی", period.start_date),
            ("تا تاریخ میلادی", period.end_date),
            ("شناسهٔ شعبه", period.branch_id),
            ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
            ("اثر انگشت نسخه", report.source_version),
            ("نسخهٔ سیاست", report.policy_version),
            ("سود ناخالص دفتر", _show(period.ledger_margin_irr, unit)),
            ("سود ناخالص تخصیص‌یافته", _show(report.allocated_margin_irr, unit)),
            ("ماندهٔ تخصیص‌نیافتهٔ دفتر", _show(report.unallocated_ledger_irr, unit)),
            ("پوشش", "، ".join(_COVERAGE.get(code, code) for code in report.coverage_limits)),
        ),
    )


_STOCK_STATES = {
    "available": "قابل عرضه",
    "quarantined": "قرنطینه",
}
_STOCK_LIMITS = {
    "gross_cost_basis": "ارزش ناخالص بر مبنای بهای ثبت‌شده",
    "stock_in_transit_excluded": "موجودی در راه خارج از پوشش",
    "cash_realization_unestimated": "زمان و مبلغ نقدشوندگی برآورد نشده است",
    "branch_scope": "محدود به شعبه‌های مجاز یا انتخابی",
    "idle_stock_value_unavailable": "ارزش بخشی از موقعیت‌ها در دسترس نیست",
}


def idle_stock_table(report: IdleStock, unit: str) -> ExportTable:
    return ExportTable(
        ("شناسهٔ کالا", "شناسهٔ انبار", "شناسهٔ شعبه", "شناسهٔ سری ساخت", "وضعیت",
         "مقدار موجودی", "آخرین ورود", "آخرین فروش", "ارزش ناخالص"),
        (
            (
                row.position.item_id, row.position.warehouse_id, row.position.branch_id,
                row.position.lot_id, _STOCK_STATES[row.position.stock_state],
                money(row.position.quantity),
                row.position.last_inbound_on, row.position.last_sale_on,
                _show(row.value_irr, unit),
            )
            for row in report.rows
        ),
        (
            ("تا تاریخ میلادی", report.as_of),
            ("روز‌های بررسی گردش", report.idle_days),
            ("اثر انگشت نسخه", report.source_version),
            ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
            ("ارزش ناخالص موجودی کم‌گردش", _show(report.gross_idle_stock_value_irr, unit)),
            ("پوشش", "، ".join(_STOCK_LIMITS[code] for code in report.coverage_limits)),
        ),
    )
