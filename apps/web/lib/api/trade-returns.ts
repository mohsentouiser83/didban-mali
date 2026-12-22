import { apiRequest } from './client';
import type { LinkedCostJournal } from './trade-documents';
import type { OrderKind } from './trade-orders';

export type ReturnRecord = {
  number?: string | null;
  id: string; invoice_id: string; invoice_line_id: string; quantity: string; reference: string; document_date: string;
  status: string; version: number | null; digest: string | null; journal_id: string | null; journal_number: string | null;
  payable_reduction_irr?: string | null; supplier_claim_irr?: string | null; inventory_cost_irr?: string | null; service_cost_irr?: string | null;
  landed_expense_irr?: string | null; landed_claim_irr?: string | null;
  linked_freight_expense_irr?: string | null; linked_freight_claim_irr?: string | null; price_difference_irr?: string | null; linked_cost_journals?: LinkedCostJournal[];
  currency_code?: string|null; original_amount?: string|null; credit_original_amount?: string|null; credit_rate_irr?: string|null; credit_rate_date?:string|null; credit_rate_version?:number|null; credit_rate_source?:string|null; carrying_rate_irr?:string|null; vat_original_amount?:string|null; vat_irr?:string|null; nonrecoverable_vat_irr?:string|null; exchange_difference_irr?: string|null;
  receivable_reduction_irr?: string | null; customer_credit_irr?: string | null; restored_cost_irr?: string | null;
};
type ReturnInput = { invoice_id: string; invoice_line_id: string; document_date: string; quantity: string; reference: string } &
  ({ receipt_line_id: string | null; return_evidence: string } | { dispatch_line_id: string; stock_state: 'available' | 'quarantined'; inspection_evidence: string });
export type LandedCostDisposition = { landed_expense_account_id: string | null; landed_claim_account_id: string | null; landed_claim_counterparty_id: string | null; landed_claim_irr: string; landed_evidence: string; linked_freight_irr?: string; linked_claim_irr?: string; price_difference_account_id?: string | null; linked_vat_reallocation_irr?: string | null; linked_evidence?: string };
const root = (id: string, kind: OrderKind) => `/api/companies/${id}/stage2/${kind === 'purchase' ? 'purchase' : 'sales'}-returns`;
export const tradeReturnsApi = {
  foreignCredit: (id:string,kind:OrderKind,returned:string,date:string,signal?:AbortSignal) => apiRequest<{currency_code:string;open_original_amount:string;open_irr:string;carrying_rate_irr:string}>(`${root(id,kind)}/${returned}/foreign-credit?as_of=${encodeURIComponent(date)}`,{signal}),
  list: (id: string, kind: OrderKind, invoice: string, signal?: AbortSignal) =>
    apiRequest<ReturnRecord[]>(`${root(id,kind)}?invoice_id=${encodeURIComponent(invoice)}`, { signal }),
  create: (id: string, kind: OrderKind, body: ReturnInput, key: string) =>
    apiRequest<ReturnRecord>(root(id,kind), { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  prepare: (id: string, kind: OrderKind, record: ReturnRecord, excessAccountId:string|null=null, landed?: LandedCostDisposition, creditRate?: {credit_rate_date:string;credit_rate_version:number;credit_rate_irr:string;credit_rate_source:string}) =>
    apiRequest<ReturnRecord>(`${root(id,kind)}/${record.id}/posting`, { method: 'PUT', body: { version: record.version, ...(kind==='purchase'?{supplier_claim_account_id:excessAccountId,...landed,...creditRate}:{customer_credit_account_id:excessAccountId}) } }),
  post: (id: string, kind: OrderKind, record: ReturnRecord) =>
    apiRequest<ReturnRecord>(`${root(id,kind)}/${record.id}/posting/post`, { method: 'POST', body: { version: record.version, digest: record.digest } }),
};
