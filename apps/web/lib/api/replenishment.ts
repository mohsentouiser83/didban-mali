import { apiRequest } from './client';
export type Policy = { id: string; item_id: string; warehouse_id: string; branch_id: string | null; minimum_quantity: string; maximum_quantity: string; lead_time_days: number; enabled: boolean; version: number };
export type Requisition = { number?: string | null; id: string; item_id: string; warehouse_id: string; order_date: string; quantity: string; basis: string; status: 'pending' | 'converted' | 'dismissed'; version: number; purchase_order_id: string | null; dismissal_reason: string | null };
export type SupplierQuote = { number?: string | null; id: string; supplier_id: string; supplier_name: string; reference: string; quoted_on: string; valid_until: string; expected_delivery_date: string | null; quantity: string; unit_price_irr: string; total_irr: string; date_status: string; evidence: string };
export type QuoteComparison = { requisition_id: string; version: number; comparison_digest: string; quotes: SupplierQuote[] };
export type TransferSuggestion = {item_id:string;branch_id:string|null;source_warehouse_id:string;destination_warehouse_id:string;lot_id:string|null;expires_on:string|null;quantity:string};
const root = (id: string) => `/api/companies/${id}/stage2/replenishment`;
const requests = (id: string) => `${root(id)}/requests`;
export const replenishmentApi = {
  transfers: (id:string,item:string,date:string,signal?:AbortSignal) => apiRequest<TransferSuggestion[]>(`${root(id)}/transfer-preview?${new URLSearchParams({...(item?{item_id:item}:{}),order_date:date})}`,{signal}),
  policies: (id: string, signal?: AbortSignal,itemId?:string,offset=0) => apiRequest<Policy[]>(`${root(id)}/policies?${new URLSearchParams({limit:'200',offset:String(offset),...(itemId?{item_id:itemId}:{})})}`, { signal }),
  save: (id: string, body: Omit<Policy,'id'|'version'> & { version: number | null }) => apiRequest<Policy>(`${root(id)}/policies`, { method: 'PUT', body }),
  get: (id: string, record: string, signal?: AbortSignal) => apiRequest<Requisition>(`${requests(id)}/${record}`, { signal }),
  list: (id: string, offset: number, signal?: AbortSignal) => apiRequest<Requisition[]>(`${requests(id)}?limit=26&offset=${offset}`, { signal }),
  submit: (id: string, body: { policy_id: string; order_date: string; basis: 'current_stock'|'after_transfers'; review_digest: string }, key: string) =>
    apiRequest<Requisition>(requests(id), { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  review: (id: string, record: Requisition, body: { action: 'convert'; counterparty_id: string; unit_price_irr: string } | { action: 'dismiss'; reason: string } | { action: 'convert_quote'; quote_id: string; comparison_digest: string; reason: string }) =>
    apiRequest<Requisition>(`${requests(id)}/${record.id}/review`, { method: 'POST', body: { ...body, version: record.version } }),
  quotes: (id: string, record: string, signal?: AbortSignal) =>
    apiRequest<QuoteComparison>(`${requests(id)}/${record}/supplier-quotes`, { signal }),
  submitQuote: (id: string, record: string, body: Omit<SupplierQuote,'id'|'supplier_name'|'total_irr'|'date_status'>, key: string) =>
    apiRequest<SupplierQuote>(`${requests(id)}/${record}/supplier-quotes`, { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
};
