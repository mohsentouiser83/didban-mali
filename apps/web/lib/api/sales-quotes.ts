import { apiRequest } from './client';
import type { OrderLineInput } from './trade-orders';

export type QuoteInput = { quoted_on: string; valid_until: string; branch_id: string | null; customer_id: string; lines: OrderLineInput[] };
export type SalesQuote = QuoteInput & { number?: string | null; id: string; digest: string; order_id: string | null; acceptance_evidence: string | null };
const root = (id: string) => `/api/companies/${id}/trade/sale/quotes`;
export const salesQuotesApi = {
  get: (id:string,quote:string,signal?:AbortSignal)=>apiRequest<SalesQuote>(`${root(id)}/${quote}`,{signal}),
  list: (id: string, offset: number, signal?: AbortSignal) => apiRequest<SalesQuote[]>(`${root(id)}?limit=26&offset=${offset}`, { signal }),
  create: (id: string, body: QuoteInput, key: string) => apiRequest<SalesQuote>(root(id), { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  convert: (id: string, quote: SalesQuote, orderDate: string, evidence: string) => apiRequest<SalesQuote>(`${root(id)}/${quote.id}/convert`, { method: 'POST', body: { digest: quote.digest, order_date: orderDate, acceptance_evidence: evidence } }),
};
