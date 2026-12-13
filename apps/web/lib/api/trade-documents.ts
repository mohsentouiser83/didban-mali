import { apiRequest } from './client';
import type { OrderKind } from './trade-orders';

export type TradeDocumentType = 'movement' | 'invoice';
export type TradeDocumentStatus = 'draft' | 'posted';

export type TradeDocumentMatch = { document_line_id: string; quantity: string };

export type TradeDocumentLineInput = {
  order_line_id: string;
  quantity: string;
  unit_price_irr?: string | null;
  matches: TradeDocumentMatch[];
};

export type TradeDocumentInput = {
  document_date: string;
  warehouse_id: string;
  lines: TradeDocumentLineInput[];
};

export type TradeDocumentLine = Omit<TradeDocumentLineInput, 'unit_price_irr' | 'matches'> & {
  id: string;
  position: number;
  item_name: string;
  unit: string;
  unit_price_irr: string | null;
  order_unit_price_irr: string;
  matches: (TradeDocumentMatch & { document_id: string })[];
};

export type TradeDocument = {
  id: string;
  document_type: TradeDocumentType;
  document_date: string;
  warehouse_id: string;
  warehouse_name: string;
  branch_id: string | null;
  version: number;
  status: TradeDocumentStatus;
  created_at: string;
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
  control_evidence: string;
  cost_evidence: string;
  lines: { receipt_line_id: string; value_irr: string }[];
};

export type ReceiptPosting = TradePostingJournal & {
  receipt_id: string;
  control_evidence: string;
  cost_evidence: string;
  total_irr: string;
  lines: (ReceiptPostingInput['lines'][number] & { item_name: string; unit: string; quantity: string })[];
};

export type PurchaseInvoicePostingInput = {
  version: number | null;
  invoice_reference: string;
  no_vat_confirmed: true;
  vat_basis: string;
  due_date: string | null;
};

export type PurchaseInvoicePosting = TradePostingJournal & {
  invoice_id: string;
  supplier_name: string;
  invoice_reference: string;
  vat_basis: string;
  due_date: string | null;
  payable_irr: string;
  outstanding_irr: string | null;
  lines: {
    invoice_line_id: string;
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
};

export type SaleDispatchPosting = TradePostingJournal & {
  dispatch_id: string;
  customer_name: string;
  control_evidence: string;
  contract_evidence: string;
  vat_basis: string;
  revenue_irr: string;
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
  no_vat_confirmed: true;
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

export const receiptPostingApi = {
  get: (scope: TradePostingScope, receiptId: string, signal?: AbortSignal) =>
    apiRequest<ReceiptPosting | null>(documentPosting(scope, 'purchase', 'movement', receiptId), { signal }),
  prepare: (scope: TradePostingScope, receiptId: string, body: ReceiptPostingInput) =>
    apiRequest<ReceiptPosting>(documentPosting(scope, 'purchase', 'movement', receiptId), { method: 'PUT', body }),
  post: (scope: TradePostingScope, receiptId: string, body: Pick<TradePostingJournal, 'version' | 'digest'>) =>
    apiRequest<ReceiptPosting>(`${documentPosting(scope, 'purchase', 'movement', receiptId)}/post`, { method: 'POST', body }),
};

export const purchaseInvoicePostingApi = {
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
