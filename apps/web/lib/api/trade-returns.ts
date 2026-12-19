import { apiRequest } from './client';
import type { LinkedCostJournal } from './trade-documents';
import type { OrderKind } from './trade-orders';

export type ReturnRecord = {
  id: string; invoice_id: string; invoice_line_id: string; quantity: string; reference: string; document_date: string;
  status: string; version: number | null; digest: string | null; journal_id: string | null; journal_number: string | null;
  payable_reduction_irr?: string | null; supplier_claim_irr?: string | null; inventory_cost_irr?: string | null;
  landed_expense_irr?: string | null; landed_claim_irr?: string | null;
  linked_freight_expense_irr?: string | null; linked_freight_claim_irr?: string | null; price_difference_irr?: string | null; linked_cost_journals?: LinkedCostJournal[];
  receivable_reduction_irr?: string | null; customer_credit_irr?: string | null; restored_cost_irr?: string | null;
};
type ReturnInput = { invoice_id: string; invoice_line_id: string; document_date: string; quantity: string; reference: string } &
  ({ receipt_line_id: string; return_evidence: string } | { dispatch_line_id: string; stock_state: 'available' | 'quarantined'; inspection_evidence: string });
export type LandedCostDisposition = { landed_expense_account_id: string | null; landed_claim_account_id: string | null; landed_claim_counterparty_id: string | null; landed_claim_irr: string; landed_evidence: string; linked_freight_irr?: string; linked_claim_irr?: string; price_difference_account_id?: string | null; linked_vat_reallocation_irr?: string | null; linked_evidence?: string };
const root = (id: string, kind: OrderKind) => `/api/companies/${id}/stage2/${kind === 'purchase' ? 'purchase' : 'sales'}-returns`;
export const tradeReturnsApi = {
  list: (id: string, kind: OrderKind, invoice: string, signal?: AbortSignal) =>
    apiRequest<ReturnRecord[]>(`${root(id,kind)}?invoice_id=${encodeURIComponent(invoice)}`, { signal }),
  create: (id: string, kind: OrderKind, body: ReturnInput, key: string) =>
    apiRequest<ReturnRecord>(root(id,kind), { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  prepare: (id: string, kind: OrderKind, record: ReturnRecord, excessAccountId:string|null=null, landed?: LandedCostDisposition) =>
    apiRequest<ReturnRecord>(`${root(id,kind)}/${record.id}/posting`, { method: 'PUT', body: { version: record.version, ...(kind==='purchase'?{supplier_claim_account_id:excessAccountId,...landed}:{customer_credit_account_id:excessAccountId}) } }),
  post: (id: string, kind: OrderKind, record: ReturnRecord) =>
    apiRequest<ReturnRecord>(`${root(id,kind)}/${record.id}/posting/post`, { method: 'POST', body: { version: record.version, digest: record.digest } }),
};
