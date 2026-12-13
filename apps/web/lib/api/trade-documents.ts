import { apiRequest } from './client';
import type { OrderKind } from './trade-orders';

export type TradeDocumentType = 'movement' | 'invoice';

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
  status: 'draft';
  created_at: string;
  lines: TradeDocumentLine[];
};

export type TradeDocumentScope = {
  companyId: string;
  kind: OrderKind;
  orderId: string;
  documentType: TradeDocumentType;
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
