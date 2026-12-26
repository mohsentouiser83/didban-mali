import { apiRequest } from './client';

export type OrderKind = 'purchase' | 'sale';

export type QuantitySource={unit:string|null;quantity:string;barcode:string|null};
export type QuantityEvidence={unit:string;quantity:string;barcode:string|null;base_unit:string;base_quantity_per_unit:string;profile_version:number};

export type OrderLine = OrderLineInput & {
  asset_category_id?: string | null;
  id: string;
  position: number;
  item_name: string;
  unit: string;
  subtotal_irr: string;
  quantity_evidence?:QuantityEvidence|null;
};

export type OrderSummary = {
  number?: string | null;
  id: string;
  kind: OrderKind;
  order_date: string;
  branch_id: string | null;
  counterparty_id: string;
  counterparty_name: string;
  contract_id?: string | null;
  contract_version?: number | null;
  sales_channel_name?: string | null;
  version: number;
  status: 'draft' | 'approved';
  workbook_import_id: string | null;
  workbook_import_version: number | null;
  subtotal_irr: string;
  created_at: string;
};

export type OrderLineInput = {
  item_id: string;
  quantity: string;
  unit_price_irr: string;
  price_rule_id?: string | null;
  quantity_source?:QuantitySource|null;
};

export type OrderInput = {
  order_date: string;
  branch_id: string | null;
  counterparty_id: string;
  sales_channel_id?: string | null;
  contract_id?: string | null;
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
