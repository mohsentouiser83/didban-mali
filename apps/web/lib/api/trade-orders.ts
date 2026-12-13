import { apiRequest } from './client';

export type OrderKind = 'purchase' | 'sale';

export type OrderLine = OrderLineInput & {
  id: string;
  position: number;
  item_name: string;
  unit: string;
  subtotal_irr: string;
};

export type OrderSummary = {
  id: string;
  kind: OrderKind;
  order_date: string;
  branch_id: string | null;
  counterparty_id: string;
  counterparty_name: string;
  version: number;
  status: 'draft';
  subtotal_irr: string;
  created_at: string;
};

export type OrderLineInput = {
  item_id: string;
  quantity: string;
  unit_price_irr: string;
};

export type OrderInput = {
  order_date: string;
  branch_id: string | null;
  counterparty_id: string;
  lines: OrderLineInput[];
};

export type Order = OrderSummary & {
  lines: OrderLine[];
};

const orders = (companyId: string, kind: OrderKind) =>
  `/api/companies/${encodeURIComponent(companyId)}/trade/${kind}/orders`;

export const tradeOrdersApi = {
  list(companyId: string, kind: OrderKind, limit: number, offset: number, signal?: AbortSignal) {
    const query = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    return apiRequest<OrderSummary[]>(`${orders(companyId, kind)}?${query}`, { signal });
  },
  get: (companyId: string, kind: OrderKind, orderId: string, signal?: AbortSignal) =>
    apiRequest<Order>(`${orders(companyId, kind)}/${encodeURIComponent(orderId)}`, { signal }),
  create: (companyId: string, kind: OrderKind, body: OrderInput, requestKey: string) =>
    apiRequest<Order>(orders(companyId, kind), {
      method: 'POST',
      body,
      headers: { 'Idempotency-Key': requestKey },
    }),
};
