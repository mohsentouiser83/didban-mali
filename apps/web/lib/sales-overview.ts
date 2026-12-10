export type SalesSettlementType = "cash" | "on_account" | "mixed";
export type SalesPaymentMode = "cash" | "non_cash";

export interface SalesOverviewSummary {
  invoice_count: number;
  cash_invoice_count: number;
  on_account_invoice_count: number;
  mixed_invoice_count: number;
  gross_sales_irr: string;
  discount_total_irr: string;
  additions_total_irr: string;
  vat_total_irr: string;
  net_sales_irr: string;
  returns_total_irr: string;
  effective_net_sales_irr: string;
  cash_amount_irr: string;
  non_cash_amount_irr: string;
  cheque_amount_irr: string;
  on_account_amount_irr: string;
  applied_credit_irr: string;
  cost_total_irr: string | null;
  gross_profit_irr: string | null;
}

export interface SalesBySettlementRow {
  settlement_type: SalesSettlementType;
  label: string;
  invoice_count: number;
  net_amount_irr: string;
  cash_amount_irr: string;
  non_cash_amount_irr: string;
  cheque_amount_irr: string;
  on_account_amount_irr: string;
  applied_credit_irr: string;
  share_pct: string;
}

export interface SalesByItemRow {
  key: string;
  item_id: string | null;
  item_code: string | null;
  item_name: string;
  line_kind: "goods" | "service";
  unit: string;
  invoice_count: number;
  quantity_sold: number;
  quantity_returned: number;
  net_quantity: number;
  gross_amount_irr: string;
  discount_irr: string;
  vat_amount_irr: string;
  net_amount_irr: string;
  cost_irr: string | null;
  gross_profit_irr: string | null;
  share_pct: string;
}

export interface SalesByWarehouseRow {
  key: string;
  warehouse_id: string | null;
  warehouse_code: string | null;
  warehouse_name: string;
  invoice_count: number;
  item_count: number;
  quantity_sold: number;
  quantity_returned: number;
  net_quantity: number;
  gross_amount_irr: string;
  discount_irr: string;
  vat_amount_irr: string;
  net_amount_irr: string;
  cost_irr: string | null;
  gross_profit_irr: string | null;
  share_pct: string;
}

export interface SalesByCounterpartyRow {
  counterparty_id: string;
  counterparty_code: string | null;
  counterparty_name: string;
  invoice_count: number;
  gross_amount_irr: string;
  discount_irr: string;
  vat_amount_irr: string;
  net_amount_irr: string;
  returns_total_irr: string;
  cash_amount_irr: string;
  non_cash_amount_irr: string;
  cheque_amount_irr: string;
  on_account_amount_irr: string;
  open_balance_irr: string;
  share_pct: string;
}

export interface SalesByDateRow {
  date: string;
  invoice_count: number;
  net_amount_irr: string;
  cash_amount_irr: string;
  non_cash_amount_irr: string;
}

export interface SalesInvoiceRow {
  id: string;
  number: string;
  issue_date: string;
  due_date: string | null;
  counterparty_id: string;
  counterparty_name: string;
  settlement_type: SalesSettlementType;
  status: string;
  net_amount_irr: string;
  cash_amount_irr: string;
  non_cash_amount_irr: string;
  cheque_amount_irr: string;
  on_account_amount_irr: string;
  applied_credit_irr: string;
  returns_total_irr: string;
  warehouse_name?: string | null;
  line_count: number;
}

export interface SalesOverviewResponse {
  company_id?: string;
  basis?: string;
  unit?: string;
  generated_at?: string;
  cost_available?: boolean;
  limitations?: string[];
  period_id: string | null;
  date_from: string | null;
  date_to: string | null;
  settlement_type: SalesSettlementType | null;
  payment_mode: SalesPaymentMode | null;
  counterparty_id: string | null;
  item_id: string | null;
  warehouse_id: string | null;
  summary: SalesOverviewSummary;
  by_settlement: SalesBySettlementRow[];
  by_item: SalesByItemRow[];
  by_warehouse: SalesByWarehouseRow[];
  by_counterparty: SalesByCounterpartyRow[];
  by_date: SalesByDateRow[];
  invoices: SalesInvoiceRow[];
}

export interface SalesOverviewFilters {
  periodId: string;
  dateFrom: string;
  dateTo: string;
  paymentFilter: string;
  counterpartyId: string;
  itemId: string;
  warehouseId: string;
}

export function buildSalesOverviewUrl(companyId: string, filters: SalesOverviewFilters): string {
  const params = new URLSearchParams();
  if (filters.periodId) params.set("period_id", filters.periodId);
  if (filters.dateFrom) params.set("date_from", filters.dateFrom);
  if (filters.dateTo) params.set("date_to", filters.dateTo);
  if (filters.paymentFilter === "mode:cash") params.set("payment_mode", "cash");
  else if (filters.paymentFilter === "mode:non_cash") params.set("payment_mode", "non_cash");
  else if (
    filters.paymentFilter === "cash" ||
    filters.paymentFilter === "on_account" ||
    filters.paymentFilter === "mixed"
  ) {
    params.set("settlement_type", filters.paymentFilter);
  }
  if (filters.counterpartyId) params.set("counterparty_id", filters.counterpartyId);
  if (filters.itemId) params.set("item_id", filters.itemId);
  if (filters.warehouseId) params.set("warehouse_id", filters.warehouseId);
  const qs = params.toString();
  return `/companies/${companyId}/reports/sales-overview${qs ? `?${qs}` : ""}`;
}
