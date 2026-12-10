"""Pydantic response schemas for sales overview reporting."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, StrictStr


class SalesOverviewSummary(BaseModel):
    invoice_count: int
    cash_invoice_count: int
    on_account_invoice_count: int
    mixed_invoice_count: int
    gross_sales_irr: StrictStr
    discount_total_irr: StrictStr
    additions_total_irr: StrictStr
    vat_total_irr: StrictStr
    net_sales_irr: StrictStr
    returns_total_irr: StrictStr
    effective_net_sales_irr: StrictStr
    cash_amount_irr: StrictStr
    non_cash_amount_irr: StrictStr
    cheque_amount_irr: StrictStr
    on_account_amount_irr: StrictStr
    applied_credit_irr: StrictStr
    cost_total_irr: StrictStr | None = None
    gross_profit_irr: StrictStr | None = None


class SalesBySettlementRow(BaseModel):
    settlement_type: Literal["cash", "on_account", "mixed"]
    label: str
    invoice_count: int
    net_amount_irr: StrictStr
    cash_amount_irr: StrictStr
    non_cash_amount_irr: StrictStr
    cheque_amount_irr: StrictStr
    on_account_amount_irr: StrictStr
    applied_credit_irr: StrictStr
    share_pct: StrictStr


class SalesByItemRow(BaseModel):
    key: str
    item_id: str | None
    item_code: str | None
    item_name: str
    line_kind: Literal["goods", "service"]
    unit: str
    invoice_count: int
    quantity_sold: int
    quantity_returned: int
    net_quantity: int
    gross_amount_irr: StrictStr
    discount_irr: StrictStr
    vat_amount_irr: StrictStr
    net_amount_irr: StrictStr
    cost_irr: StrictStr | None = None
    gross_profit_irr: StrictStr | None = None
    share_pct: StrictStr


class SalesByWarehouseRow(BaseModel):
    key: str
    warehouse_id: str | None
    warehouse_code: str | None
    warehouse_name: str
    invoice_count: int
    item_count: int
    quantity_sold: int
    quantity_returned: int
    net_quantity: int
    gross_amount_irr: StrictStr
    discount_irr: StrictStr
    vat_amount_irr: StrictStr
    net_amount_irr: StrictStr
    cost_irr: StrictStr | None = None
    gross_profit_irr: StrictStr | None = None
    share_pct: StrictStr


class SalesByCounterpartyRow(BaseModel):
    counterparty_id: str
    counterparty_code: str | None
    counterparty_name: str
    invoice_count: int
    gross_amount_irr: StrictStr
    discount_irr: StrictStr
    vat_amount_irr: StrictStr
    net_amount_irr: StrictStr
    returns_total_irr: StrictStr
    cash_amount_irr: StrictStr
    non_cash_amount_irr: StrictStr
    cheque_amount_irr: StrictStr
    on_account_amount_irr: StrictStr
    open_balance_irr: StrictStr
    share_pct: StrictStr


class SalesByDateRow(BaseModel):
    date: date
    invoice_count: int
    net_amount_irr: StrictStr
    cash_amount_irr: StrictStr
    non_cash_amount_irr: StrictStr


class SalesInvoiceRow(BaseModel):
    id: str
    number: str
    issue_date: date
    due_date: date | None
    counterparty_id: str
    counterparty_name: str
    settlement_type: Literal["cash", "on_account", "mixed"]
    status: str
    net_amount_irr: StrictStr
    cash_amount_irr: StrictStr
    non_cash_amount_irr: StrictStr
    cheque_amount_irr: StrictStr
    on_account_amount_irr: StrictStr
    applied_credit_irr: StrictStr
    returns_total_irr: StrictStr
    warehouse_name: str | None = None
    line_count: int


class SalesOverviewResponse(BaseModel):
    company_id: str
    basis: str = "commercial_documents"
    unit: str = "IRR"
    generated_at: str
    cost_available: bool = True
    limitations: list[str] = []
    period_id: str | None
    date_from: date | None
    date_to: date | None
    settlement_type: Literal["cash", "on_account", "mixed"] | None
    payment_mode: Literal["cash", "non_cash"] | None
    counterparty_id: str | None
    item_id: str | None
    warehouse_id: str | None
    summary: SalesOverviewSummary
    by_settlement: list[SalesBySettlementRow]
    by_item: list[SalesByItemRow]
    by_warehouse: list[SalesByWarehouseRow]
    by_counterparty: list[SalesByCounterpartyRow]
    by_date: list[SalesByDateRow]
    invoices: list[SalesInvoiceRow]
