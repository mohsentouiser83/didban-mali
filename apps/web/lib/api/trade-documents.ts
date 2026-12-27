import type { RegisterMode, RegisterSource } from '../trade-navigation';
import { apiRequest } from './client';
import type { Journal } from './journals';
import type { OrderKind } from './trade-orders';
import type { CostBasis } from './purchase-operations';

export type TradeDocumentType = 'movement' | 'invoice';
export type TradeDocumentStatus = 'draft' | 'posted' | 'withdrawn';

export type TradeDocumentMatch = { document_line_id: string; quantity: string };

export type TradeDocumentLineInput = {
  order_line_id: string;
  quantity: string;
  lot_id?: string | null;
  unit_price_irr?: string | null;
  unit_price_currency?: string | null;
  matches: TradeDocumentMatch[];
};

export type InvoiceCostInput = {cost_date:string;counterparty_id:string|null;basis:CostBasis;amount_irr:string;reference:string};

export type TradeDocumentInput = {
  document_date: string;
  warehouse_id: string;
  currency_code?: string | null;
  rate_effective_date?: string | null;
  rate_version?: number | null;
  rate_irr?: string | null;
  rate_source?: string | null;
  lines: TradeDocumentLineInput[];
  costs?:InvoiceCostInput[];
};

export type TradeDocumentLine = Omit<TradeDocumentLineInput, 'unit_price_irr' | 'matches'> & {
  asset_category_id?: string | null;
  assets_registered?: boolean;
  id: string;
  position: number;
  item_name: string;
  unit: string;
  unit_price_irr: string | null;
  order_unit_price_irr: string;
  unit_discount?: string | null;
  available_match_quantity?: string | null;
  matches: (TradeDocumentMatch & { document_id: string })[];
};

export type TradeDocument = {
  number?: string | null;
  id: string;
  document_type: TradeDocumentType;
  document_date: string;
  warehouse_id: string | null;
  warehouse_name: string;
  branch_id: string | null;
  version: number;
  status: TradeDocumentStatus;
  created_at: string;
  currency_code?: string | null;
  rate_effective_date?: string | null;
  rate_version?: number | null;
  rate_irr?: string | null;
  rate_source?: string | null;
  original_currency_amount?: string | null;
  lines: TradeDocumentLine[];
};

export type TradeDocumentScope = {
  companyId: string;
  kind: OrderKind;
  orderId: string;
  documentType: TradeDocumentType;
};

export type TradePostingScope = Pick<TradeDocumentScope, 'companyId' | 'orderId'>;

export type TradePostingJournal = {
  number?: string | null;
  journal_id: string;
  journal_number: string | null;
  version: number;
  digest: string;
  status: 'draft' | 'posted';
  entries: { account_code: string; account_title: string; side: 'debit' | 'credit'; amount_irr: string }[];
  posted_at: string | null;
};

export type ReceiptPostingInput = {
  version: number | null;
  control_confirmed: true;
  in_transit?: boolean;
  control_evidence: string;
  cost_evidence: string;
  lines: { receipt_line_id: string; value_irr: string }[];
};

export type ReceiptPosting = TradePostingJournal & {
  receipt_id: string;
  in_transit: boolean;
  control_evidence: string;
  cost_evidence: string;
  total_irr: string;
  lines: (ReceiptPostingInput['lines'][number] & { item_name: string; unit: string; quantity: string })[];
};

export type PurchaseInvoicePostingInput = {
  version: number | null;
  invoice_reference: string;
  no_vat_confirmed: boolean;
  expected_vat_irr?: string | null;
  expected_vat_original?: string | null;
  recoverable_vat_confirmed?: boolean;
  nonrecoverable_vat_confirmed?: boolean;
  nonrecoverable_vat_line_ids?: string[];
  vat_basis: string;
  due_date: string | null;
};

export type LinkedCostJournal = {journal_id: string; branch_id: string | null; version: number; digest: string; entries: TradePostingJournal['entries']};

export type PurchaseInvoicePosting = TradePostingJournal & {
  linked_cost_journals?: LinkedCostJournal[];
  invoice_id: string;
  supplier_name: string;
  invoice_reference: string;
  vat_basis: string;
  due_date: string | null;
  payable_irr: string;
  vat_irr?: string | null;
  vat_original_amount?:string|null;
  nonrecoverable_vat_irr?: string | null;
  outstanding_irr: string | null;
  currency_code?:string|null; original_amount?:string|null; open_original_amount?:string|null; rate_irr?:string|null; rate_source?:string|null; rate_version?:string|null; rate_effective_date?:string|null;
  lines: {
    invoice_line_id: string;
    asset_category_id?: string | null;
    item_name: string;
    unit: string;
    quantity: string;
    net_irr: string;
    matches: { receipt_id: string; receipt_line_id: string; quantity: string; cleared_irr: string }[];
  }[];
};

export type SaleDispatchPostingInput = {
  version: number | null;
  control_confirmed: true;
  control_evidence: string;
  contract_confirmed: true;
  contract_evidence: string;
  no_vat_confirmed: true;
  vat_basis: string;
  margin_exception_reason?:string|null;
};

export type SaleDispatchPosting = TradePostingJournal & {
  dispatch_id: string;
  customer_name: string;
  control_evidence: string;
  contract_evidence: string;
  vat_basis: string;
  revenue_irr: string;
  margin_review?:{lines:{dispatch_line_id:string;rule_id:string;rule_version:number;margin_irr:string;unit_margin_floor_irr:string;below_floor:boolean}[];exception_reason:string|null}|null;
  cost_irr: string;
  unbilled_irr: string | null;
  billed_irr?: string;
  lines: {
    dispatch_line_id: string;
    item_name: string;
    unit: string;
    quantity: string;
    revenue_irr: string;
    cost_irr: string;
    layers: { received_on: string; quantity: string; cost_irr: string }[];
    invoice_matches?: { invoice_id: string; invoice_line_id: string; quantity: string; relieved_irr: string }[];
  }[];
};

export type SaleInvoiceBillingTiming = 'after_delivery' | 'before_delivery';

export type SaleInvoicePostingInput = {
  version: number | null;
  invoice_reference: string;
  entitlement_confirmed: true;
  entitlement_evidence: string;
  no_vat_confirmed: boolean;
  expected_vat_irr?: string | null;
  discount?: {invoice_irr:string; lines:{invoice_line_id:string;amount_irr:string}[]; evidence:string|null}|null;
  vat_basis: string;
  due_date: string | null;
  billing_timing?: SaleInvoiceBillingTiming;
  delivery_obligation_evidence?: string | null;
};

export type SaleInvoicePosting = TradePostingJournal & {
  invoice_id: string;
  customer_name: string;
  invoice_reference: string;
  entitlement_evidence: string;
  vat_basis: string;
  due_date: string | null;
  receivable_irr: string;
  vat_irr?: string | null;
  discount_evidence?: string | null;
  outstanding_irr: string | null;
  billing_timing?: SaleInvoiceBillingTiming;
  delivery_obligation_evidence?: string | null;
  undelivered_irr?: string | null;
  lines: {
    invoice_line_id: string;
    item_name: string;
    unit: string;
    quantity: string;
    net_irr: string;
    line_discount_irr?: string;
    invoice_discount_irr?: string;
    matches: { dispatch_id: string; dispatch_line_id: string; quantity: string; cleared_irr: string }[];
  }[];
};

const documents = ({ companyId, kind, orderId, documentType }: TradeDocumentScope) =>
  `/api/companies/${encodeURIComponent(companyId)}/trade/${kind}/orders/${encodeURIComponent(orderId)}/documents/${documentType}`;

export const tradeDocumentsApi = {
  list(scope: TradeDocumentScope, limit: number, offset: number, signal?: AbortSignal, warehouseId?: string) {
    const query = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (warehouseId) query.set('warehouse_id', warehouseId);
    return apiRequest<TradeDocument[]>(`${documents(scope)}?${query}`, { signal });
  },
  get: (scope: TradeDocumentScope, documentId: string, signal?: AbortSignal) =>
    apiRequest<TradeDocument>(`${documents(scope)}/${encodeURIComponent(documentId)}`, { signal }),
  create: (scope: TradeDocumentScope, body: TradeDocumentInput, requestKey: string) =>
    apiRequest<TradeDocument>(documents(scope), {
      method: 'POST',
      body,
      headers: { 'Idempotency-Key': requestKey },
    }),
};

const documentPosting = (scope: TradePostingScope, kind: OrderKind, documentType: TradeDocumentType, id: string) =>
  `${documents({ ...scope, kind, documentType })}/${encodeURIComponent(id)}/posting`;

export type TransitArrival = { journal: Journal; arrival_id: string; receipt_line_id: string; quantity: string; value_irr: string; physical_evidence: string };
export type TransitArrivalInput = { arrival_id: string; receipt_line_id: string; document_date: string; quantity: string; evidence: string };

export const receiptPostingApi = {
  arrivals: (scope: TradePostingScope, receiptId: string, signal?: AbortSignal) =>
    apiRequest<TransitArrival[]>(`${documentPosting(scope, 'purchase', 'movement', receiptId)}/arrivals`, { signal }),
  prepareArrival: (scope: TradePostingScope, receiptId: string, body: TransitArrivalInput) =>
    apiRequest<TransitArrival>(`${documentPosting(scope, 'purchase', 'movement', receiptId)}/arrivals`, { method: 'POST', body }),
  postArrival: (scope: TradePostingScope, receiptId: string, row: TransitArrival) =>
    apiRequest<TransitArrival>(`${documentPosting(scope, 'purchase', 'movement', receiptId)}/arrivals/${row.journal.id}/post`, { method: 'POST', body: {version: row.journal.version, digest: row.journal.digest} }),
  get: (scope: TradePostingScope, receiptId: string, signal?: AbortSignal) =>
    apiRequest<ReceiptPosting | null>(documentPosting(scope, 'purchase', 'movement', receiptId), { signal }),
  prepare: (scope: TradePostingScope, receiptId: string, body: ReceiptPostingInput) =>
    apiRequest<ReceiptPosting>(documentPosting(scope, 'purchase', 'movement', receiptId), { method: 'PUT', body }),
  post: (scope: TradePostingScope, receiptId: string, body: Pick<TradePostingJournal, 'version' | 'digest'>) =>
    apiRequest<ReceiptPosting>(`${documentPosting(scope, 'purchase', 'movement', receiptId)}/post`, { method: 'POST', body }),
};

export type PurchaseInvoiceMatchReview = {
  invoice_id:string;order_id:string;match_status:'matched'|'needs_review'|'posted'|'withdrawn';
  blocking_field:string|null;blocking_reason:string|null;
  lines:{invoice_line_id:string;order_line_id:string;quantity:string|number;ordered_quantity:string|number;unit_price_irr:string|number|null;order_unit_price_irr:string|number;matches:{receipt_line_id:string;requested_quantity:string|number;posted_receipt_id:string|null;receipt_date:string|null;received_quantity:string|number|null;received_value_irr:string|number|null;posted_allocated_quantity:string|number|null}[]}[];
};

export const purchaseInvoicePostingApi = {
  matchReview:(scope:TradePostingScope,invoiceId:string,signal?:AbortSignal)=>apiRequest<PurchaseInvoiceMatchReview>(`${documentPosting(scope,'purchase','invoice',invoiceId)}/match-review`,{signal}),
  withdraw:(scope:TradePostingScope,invoiceId:string,body:{version:number;reason:string})=>apiRequest<{invoice_id:string;reason:string;withdrawn_at:string}>(`${documentPosting(scope,'purchase','invoice',invoiceId)}/withdraw`,{method:'POST',body}),
  get: (scope: TradePostingScope, invoiceId: string, signal?: AbortSignal) =>
    apiRequest<PurchaseInvoicePosting | null>(documentPosting(scope, 'purchase', 'invoice', invoiceId), { signal }),
  prepare: (scope: TradePostingScope, invoiceId: string, body: PurchaseInvoicePostingInput) =>
    apiRequest<PurchaseInvoicePosting>(documentPosting(scope, 'purchase', 'invoice', invoiceId), { method: 'PUT', body }),
  post: (scope: TradePostingScope, invoiceId: string, body: Pick<TradePostingJournal, 'version' | 'digest'>) =>
    apiRequest<PurchaseInvoicePosting>(`${documentPosting(scope, 'purchase', 'invoice', invoiceId)}/post`, { method: 'POST', body }),
};

export const saleDispatchPostingApi = {
  get: (scope: TradePostingScope, dispatchId: string, signal?: AbortSignal) =>
    apiRequest<SaleDispatchPosting | null>(documentPosting(scope, 'sale', 'movement', dispatchId), { signal }),
  prepare: (scope: TradePostingScope, dispatchId: string, body: SaleDispatchPostingInput) =>
    apiRequest<SaleDispatchPosting>(documentPosting(scope, 'sale', 'movement', dispatchId), { method: 'PUT', body }),
  post: (scope: TradePostingScope, dispatchId: string, body: Pick<TradePostingJournal, 'version' | 'digest'>) =>
    apiRequest<SaleDispatchPosting>(`${documentPosting(scope, 'sale', 'movement', dispatchId)}/post`, { method: 'POST', body }),
};

export const saleInvoicePostingApi = {
  get: (scope: TradePostingScope, invoiceId: string, signal?: AbortSignal) =>
    apiRequest<SaleInvoicePosting | null>(documentPosting(scope, 'sale', 'invoice', invoiceId), { signal }),
  prepare: (scope: TradePostingScope, invoiceId: string, body: SaleInvoicePostingInput) =>
    apiRequest<SaleInvoicePosting>(documentPosting(scope, 'sale', 'invoice', invoiceId), { method: 'PUT', body }),
  post: (scope: TradePostingScope, invoiceId: string, body: Pick<TradePostingJournal, 'version' | 'digest'>) =>
    apiRequest<SaleInvoicePosting>(`${documentPosting(scope, 'sale', 'invoice', invoiceId)}/post`, { method: 'POST', body }),
};

export type InvoiceRegisterRow = {
  number?: string | null;
  id: string;
  invoice_id: string;
  order_id: string;
  counterparty_name: string;
  reference: string | null;
  document_date: string;
  status: TradeDocumentStatus;
  is_service: boolean;
  has_assets: boolean;
  amount_irr: string | null;
  currency_code?:string|null; original_amount?:string|null;
};

export function listInvoiceRegister(id: string, source: RegisterSource, mode: RegisterMode, limit: number, offset: number, signal: AbortSignal) {
  const { kind, services, assetsOnly, excludeAssets } = source;
  const returns = mode === 'returns';
  const query = new URLSearchParams({ returns: String(returns), services: String(services), limit: String(limit), offset: String(offset) });
  if (assetsOnly) query.set('assets_only', 'true');
  if (excludeAssets) query.set('exclude_assets', 'true');
  if (mode === 'returnSources') query.set('return_sources', 'true');
  return apiRequest<InvoiceRegisterRow[]>(`/api/companies/${id}/trade/${kind}/invoice-register?${query}`, { signal });
}

export type ServiceInvoiceInput = {
  document_date: string;
  branch_id: string | null;
  supplier_id: string;
  lines: {item_id: string; quantity: string; unit_price_irr?: string; unit_price_currency?: string; account_id: string}[];
  currency_code?: string; rate_effective_date?: string; rate_version?: number; rate_irr?: string; rate_source?: string;
  review: PurchaseInvoicePostingInput;
};
export function createServiceInvoice(id: string, body: ServiceInvoiceInput, key: string) {
  return apiRequest<{ order_id: string; posting: PurchaseInvoicePosting }>(`/api/companies/${id}/trade/purchase/service-invoices`, {method: 'POST', body, headers: {'Idempotency-Key': key}});
}


export type DirectInvoiceInput = Omit<TradeDocumentInput,'lines' | 'warehouse_id'> & {
  warehouse_id: string | null;
  branch_id:string|null; counterparty_id:string;
  lines: {item_id:string;quantity:string;unit_price_irr?:string|null;unit_price_currency?:string|null;unit_discount?:string|null;asset_category_id?:string}[];
};
export function createDirectInvoice(id:string,kind:OrderKind,body:DirectInvoiceInput,key:string) {
  return apiRequest<{order_id:string;invoice:TradeDocument}>(`/api/companies/${id}/trade/${kind}/direct-invoices`,{method:'POST',body,headers:{'Idempotency-Key':key}});
}


export type PurchaseVatDraft = {
  document_date: string;
  lines: { item_id: string; quantity: string; unit_price_irr: string; unit_discount: string }[];
};

export function previewDirectPurchaseVat(id: string, body: PurchaseVatDraft, signal: AbortSignal) {
  return apiRequest<{
    basis_irr: string;
    calculated_vat_irr: string | null;
    missing_rules?: boolean;
    fractional_rial: boolean;
  }>(`/api/companies/${id}/trade/purchase/direct-invoice-vat`, { method: 'POST', body, signal });
}
