import { apiRequest } from './client';
import type { Forecast, Driver } from './liquidity';
import type { StandardReport } from './standard-reports';
import type { OpenItem } from './stage-two';
import type { WorkSource } from './finance-work';
import type { TransferSuggestion } from './replenishment';

export type Cadence = 'daily' | 'weekly' | 'monthly';
export type Topic = 'margin' | 'cash' | 'purchasing' | 'collections';
export type FinancialFact = { key: string; label: string; amount_irr: string | null; source_path: string; day: string | null; source_id: string | null; reason: string | null; position: number | null };
export type FinancialExplanation = { topic: Topic; title: string; as_of: string; start_date: string | null; status: string; text: string; facts: FinancialFact[]; coverage_limits: string[]; source_version: string; policy_version: number };
export type ReadinessFinding = { kind: string; source_id: string | null; status: string; verified_through: string | null; relevant_amount_irr: string | null; impact: string; source_path: string | null };
export type DecisionReadiness = { as_of: string; usable_cash_irr: string | null; findings: ReadinessFinding[]; coverage_limits: string[]; policy_version: number };
export type MarginDriver = { account_id: string; account_code: string; label: string; contribution_irr: string; evidence_path: string };
export type Margin = { revenue_irr: string; cost_of_sales_irr: string; gross_profit_irr: string; drivers: MarginDriver[]; report_source_version: string; coverage_limits: string[] };
export type ReviewMeasure = { key: string; amount_irr: string | null; basis: string; source_path: string | null; source_version: string | null; coverage_limits: string[] };
export type ReviewAction = { code: string; action: string; expected_date: string | null; amount_irr: string | null; reference: string; source_path: string };
type BudgetReview = { fiscal_year: number; branch_id: string | null; order_branch_scope: string; as_of: string; approved_limit_irr: string | null; approved_version: number | null; actual_irr: string; committed_irr: string; available_irr: string | null; source_path: string };
type CloseBlocker = { id: string; control: string; description: string; version: number; owner_membership_id: string; source_path: string };
export type FinancialReview = {
  profile: 'commercial' | 'manufacturing'; cadence: Cadence; cash: Forecast; readiness: DecisionReadiness;
  income: StandardReport | null; unavailable_sources: string[]; policy_version: number;
  commercial: { margin: Margin | null; working_capital: ReviewMeasure[]; actions: ReviewAction[]; idle_stock_path: string | null } | null;
  monthly_controls: { purchase_budget: BudgetReview | null; open_close_blockers: CloseBlocker[] | null } | null;
};
export type PeriodQuery = { start_date: string; end_date: string; branch_id?: string };
export type ComparisonQuery = PeriodQuery & { comparison_start_date: string; comparison_end_date: string };
export type MarginBasis = { start_date: string; end_date: string; source_path: string; margin: Margin };
export type MarginComparison = {
  current: MarginBasis; comparison: MarginBasis; revenue_change_irr: string | null; cost_of_sales_change_irr: string | null; gross_profit_change_irr: string | null;
  changes: { account_id: string; account_code: string; label: string; comparison_irr: string | null; current_irr: string | null; contribution_irr: string | null; comparison_evidence: string | null; current_evidence: string | null }[];
  coverage_limits: string[]; delivery_variance_path: string | null; policy_version: number;
};
export type DeliveryPeriod = { start_date: string; end_date: string; branch_id: string | null; delivery_margin_irr: string | null; booked_discount_irr: string | null; sales_return_irr: string | null; late_purchase_cost_irr: string | null; other_ledger_irr: string | null; ledger_margin_irr: string | null; coverage_limits: string[]; source_version: string };
export type MarginEffect = 'price' | 'volume' | 'mix' | 'unit_cost' | 'assortment';
export type MarginVariance = {
  comparison: DeliveryPeriod; current: DeliveryPeriod;
  items: { item_id: string; item_name: string; unit: string; state: string; comparison_quantity: string; current_quantity: string; comparison_revenue_irr: string; current_revenue_irr: string; comparison_cost_irr: string; current_cost_irr: string; margin_change_irr: string; effects: Record<MarginEffect, { irr: string; exact_numerator: string; exact_denominator: string } | null> }[];
  delivery_effects_irr: Record<MarginEffect, string> | null; delivery_margin_change_irr: string | null; booked_discount_change_irr: string | null; sales_return_change_irr: string | null; late_purchase_cost_change_irr: string | null; other_ledger_change_irr: string | null; ledger_margin_change_irr: string | null; coverage_limits: string[]; source_version: string; evidence_path: string; export_path: string; policy_version: string; rounding_policy: string;
};
export type EvidenceMovement = {
  kind: 'delivery'; item_id: string; item_name: string; unit: string; quantity: string; revenue_irr: string; cost_irr: string; document_date: string; journal_id: string; journal_version: number; document_path: string; cost_path: string; customer_name: string | null; sales_channel_name: string | null;
} | {
  kind: 'sales_return'; item_name: string; revenue_change_irr: string; cost_change_irr: string; evidence_path: string; customer_name: string | null;
} | {
  kind: 'booked_discount' | 'sales_return' | 'late_purchase_cost' | 'other_ledger'; amount_irr: string; document_date: string; journal_id: string; journal_version: number; evidence_path: string; operation_path: string | null;
};
export type MarginEvidence = { period: DeliveryPeriod; source_version: string; total: number; rows: EvidenceMovement[] };
export type ProfitabilityBy = 'item' | 'customer' | 'channel';
export type ProfitabilityGroup = { id: string | null; name: string; net_revenue_irr: string; net_cost_irr: string; gross_profit_irr: string; collection: { open_irr: string; overdue_irr: string; undated_irr: string } | null; evidence_path: string };
export type Profitability = { by: ProfitabilityBy; period: DeliveryPeriod; groups: ProfitabilityGroup[]; allocated_margin_irr: string | null; unallocated_ledger_irr: string | null; coverage_limits: string[]; source_version: string; export_path: string; policy_version: string };
export type ProfitabilityEvidence = { source_version: string; group: ProfitabilityGroup; rows: EvidenceMovement[]; total: number; open_invoices: OpenItem[]; open_invoice_total: number };
export type IdleStock = { as_of: string; idle_days: number; total_positions: number; gross_idle_stock_value_irr: string | null;
  rows: { position: { item_id: string; warehouse_id: string; branch_id: string | null; lot_id: string | null; stock_state: string; quantity: string; expires_on: string | null; last_inbound_on: string | null; last_sale_on: string | null; sold_in_window: string; expiry_status: string; idle: boolean }; value_irr: string | null; evidence_path: string }[];
  coverage_limits: string[]; source_version: string; export_path: string; policy_version: number };
export type PaymentEvidence = { version: number; status: string; promised_on: string | null; currency_code: string; promised_amount: string | null; full_balance_at_capture: boolean; source_path: string };
export type CollectionRow = { item: OpenItem; approved_timing: Driver; payment_evidence: PaymentEvidence | null; priority: string; in_horizon_promise_scenario_inflow_irr: string | null; followup_source: WorkSource | null; credit_review_path: string; open_items_path: string };
export type CollectionReview = { as_of: string; total_open_irr: string; total: number; rows: CollectionRow[]; source_version: string; export_path: string; policy_version: number };
export type ReplenishmentAssumptions = { item_id: string; warehouse_id: string; branch_id: string | null; order_date: string; purchase_unit_irr: string | null; transfer_charge_irr: string | null; transfer_arrival_date: string | null };
export type ReplenishmentComparison = { assumptions: ReplenishmentAssumptions; policy_id: string; policy_version: number; target_date: string; baseline_evidence: Record<string, string | number | boolean | null>; transfers: TransferSuggestion[]; options: { action: string; new_purchase_quantity: string; candidate_transfer_quantity: string; below_policy_minimum_quantity_at_target_date: string | null; modeled_new_spend_irr: string | null; change_in_new_spend_irr: string | null }[]; coverage_limits: string[]; source_version: string; planning_path: string; transfer_path: string };
export type DiscountAssumptions = { quote_id: string; quote_digest: string; line_position: number; alternatives: string[]; estimated_unit_cost_irr: string | null };
type DiscountOption = { discount_percent: string; unit_price_irr: string; revenue_irr: string; discount_amount_irr: string; estimated_gross_margin_irr: string | null };
export type DiscountComparison = { assumptions: DiscountAssumptions; item_id: string; quantity: string; baseline: DiscountOption; alternatives: DiscountOption[]; source_path: string; source_version: string; coverage_limits: string[] };
export type JournalEvidence = { journal_id: string; journal_version: number; journal_digest: string; journal_number: string | null; document_date: string; position: number; account_code: string; account_title: string; side: string; amount_irr: string; opening: boolean };
export type ModelUsage = { utc_day: string; reserved_attempts: number; limit: number | null; remaining_attempts: number | null };

const root = (id: string) => `/api/companies/${id}/financial-review`;
const query = (params: Record<string, string>) => new URLSearchParams(params).toString();
export const financialReviewApi = {
  readiness: (id: string, asOf: string, signal?: AbortSignal) => apiRequest<DecisionReadiness>(`${root(id)}/readiness?${query({ as_of: asOf })}`, { signal }),
  review: (id: string, cadence: Cadence, asOf: string, signal?: AbortSignal) => apiRequest<FinancialReview>(`${root(id)}/${cadence}?${query({ as_of: asOf })}`, { signal }),
  explain: (id: string, topic: Topic, asOf: string, signal?: AbortSignal) => apiRequest<FinancialExplanation>(`${root(id)}/explanations/${topic}?${query({ as_of: asOf })}`, { signal }),
  margin: (id: string, params: ComparisonQuery, signal?: AbortSignal) => apiRequest<MarginComparison>(`${root(id)}/margin-comparison?${query(params)}`, { signal }),
  variance: (id: string, params: ComparisonQuery, signal?: AbortSignal) => apiRequest<MarginVariance>(`${root(id)}/margin-variance?${query(params)}`, { signal }),
  profitability: (id: string, by: ProfitabilityBy, params: PeriodQuery, signal?: AbortSignal) => apiRequest<Profitability>(`${root(id)}/profitability/${by}?${query(params)}`, { signal }),
  idleStock: (id: string, params: { as_of: string; idle_days: string; offset: string; limit: string; branch_id?: string; source_version?: string }, signal?: AbortSignal) => apiRequest<IdleStock>(`${root(id)}/idle-stock?${query(params)}`, { signal }),
  collections: (id: string, asOf: string, offset: number, version: string | null, signal?: AbortSignal) => apiRequest<CollectionReview>(`${root(id)}/collections-priority?${query({ as_of: asOf, limit: '50', offset: String(offset), ...(version ? { source_version: version } : {}) })}`, { signal }),
  comparePromise: (id: string, asOf: string, invoiceId: string, version: string) => apiRequest<Forecast>(`${root(id)}/collections-priority/compare`, { method: 'POST', body: { as_of: asOf, invoice_id: invoiceId, source_version: version } }),
  replenish: (id: string, body: ReplenishmentAssumptions) => apiRequest<ReplenishmentComparison>(`${root(id)}/replenishment-scenarios`, { method: 'POST', body }),
  discounts: (id: string, body: DiscountAssumptions) => apiRequest<DiscountComparison>(`${root(id)}/discount-scenarios`, { method: 'POST', body }),
  modelUsage: (id: string, day: string | null, signal?: AbortSignal) => apiRequest<ModelUsage>(`/api/companies/${id}/assistant/model-usage${day ? `?utc_day=${day}` : ''}`, { signal }),
};
