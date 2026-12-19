import { apiRequest } from './client';
import type { OrderKind } from './trade-orders';

export type ApprovalReview = { order_id: string; version: number; digest: string };
type BudgetDecision = {budget_id:string;budget_version:number;actual_irr:string;committed_irr:string;order_commitment_irr:string;available_after_irr:string;exception_reason:string|null};
type BudgetAssessment = Omit<BudgetDecision,'exception_reason'> & {project_id:string|null;cost_center_id:string|null;exceeds_limit:boolean;overrun_policy:'block'|'allow_exception'};
export type PurchaseReview = ApprovalReview & {
  approval: { warehouse_id: string; expected_receipt_date: string; approved_at: string } | null;
  lines: { order_line_id: string; item_id: string; received_quantity: string; remaining_quantity: string; remaining_value_irr: string }[];
  remaining_value_irr: string;
  budget_assessments: BudgetAssessment[];
  budget_decision: BudgetDecision | null;
  budget_decisions: BudgetDecision[];
  exception_budget_digest: string | null;
};
export type SalesReview = ApprovalReview & { approved_at: string | null; exception_reason: string | null };
export type CreditSnapshot = {
  coverage: 'company' | 'visible_branches';
  limit_irr: string | null;
  credit_group?:string|null;
  open_receivables_irr: string;
  unbilled_deliveries_irr: string;
  order_commitments_irr: string;
  available_credit_irr: string | null;
};
const path = (companyId: string, kind: OrderKind, orderId: string) => `/api/companies/${companyId}/trade/${kind}/orders/${orderId}`;

export const tradeApprovalApi = {
  credit: (id: string, party: string, date: string, signal?: AbortSignal) =>
    apiRequest<CreditSnapshot>(`/api/companies/${id}/stage2/credit-snapshot?${new URLSearchParams({ counterparty_id: party, as_of: date })}`, { signal }),
  purchase: (id: string, order: string, signal?: AbortSignal) =>
    apiRequest<PurchaseReview>(`${path(id, 'purchase', order)}/approval`, { signal }),
  sale: (id: string, order: string, signal?: AbortSignal) =>
    apiRequest<SalesReview>(`${path(id, 'sale', order)}/approval`, { signal }),
  approvePurchase: (id: string, order: string, body: { version: number; digest: string; warehouse_id: string; expected_receipt_date: string; exception_reason: string | null; exception_budget_digest: string | null }) =>
    apiRequest<PurchaseReview>(`${path(id, 'purchase', order)}/approve`, { method: 'POST', body }),
  approveSale: (id: string, order: string, body: { version: number; digest: string; exception_reason: string | null }) =>
    apiRequest<SalesReview>(`${path(id, 'sale', order)}/approve`, { method: 'POST', body }),
};
