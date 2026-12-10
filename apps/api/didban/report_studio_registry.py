"""Shared, server-side contract for Report Studio sources and widgets."""

from __future__ import annotations

from typing import Final

WIDGET_TYPES: Final = {"kpi_card", "line_chart", "bar_chart", "donut_chart", "data_table", "ai_summary"}
ENTITY_TYPES: Final = {"invoices", "ledger", "parties", "cheques", "payroll", "inventory", "dimensions"}
METRICS_BY_ENTITY: Final[dict[str, frozenset[str]]] = {
    "invoices": frozenset({"total_amount", "sales_total", "sales_unpaid", "sales_overdue", "invoice_count"}),
    "ledger": frozenset({"total_amount", "metric", "journal_lines", "statement_metrics", "statement_accounts", "daily_cash", "revenue", "expense", "pre_tax_profit", "net_profit", "cash", "ar_ledger", "ap_trade_ledger", "debt_total_ledger", "ar_invoice", "ap_invoice", "ar_difference", "ap_difference", "revenue_vs_expense"}),
    "parties": frozenset({"top_debtors", "top_creditors"}),
    "cheques": frozenset({"cheques_in_transit", "cheques_payable", "cheques_bounced", "cheques_maturity"}),
    "payroll": frozenset({"imported_payroll"}),

    "inventory": frozenset({"stock_value"}),

    "dimensions": frozenset({"dimension_totals"}),

}


def validate_widget_contract(entity: str, metric: str, widget_type: str, section_basis: str = "all") -> str | None:
    if entity not in ENTITY_TYPES:
        return "منبع دادهٔ ویجت پشتیبانی نمی‌شود."
    if widget_type not in WIDGET_TYPES:
        return "نوع ویجت پشتیبانی نمی‌شود."
    if metric not in METRICS_BY_ENTITY.get(entity, frozenset()):
        return "شاخص انتخاب‌شده برای این منبع داده پشتیبانی نمی‌شود."
    if metric in {"daily_cash", "imported_payroll", "journal_lines", "statement_metrics", "statement_accounts"} and widget_type != "data_table":
        return "این شاخص فقط در جدول قابل نمایش است."
    if metric == "imported_payroll" and section_basis not in {"all", "payroll"}:
        return "مبنای بخش با منبع حقوق سازگار نیست."
    if metric == "daily_cash" and section_basis not in {"all", "bank"}:
        return "مبنای بخش با منبع بانک سازگار نیست."
    return None


def metric_options() -> dict[str, list[str]]:
    return {entity: sorted(metrics) for entity, metrics in METRICS_BY_ENTITY.items()}
