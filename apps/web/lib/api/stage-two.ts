import { apiRequest } from './client';
import type { InventoryDocumentType, InventoryDirection } from '@/lib/inventory-documents';

type Position = { item_id: string; warehouse_id: string; branch_id: string | null; lot_id: string | null; stock_state: 'available' | 'in_transit' | 'quarantined' };
export type StockBalance = Position & { ownership: string; quantity: string; reserved_quantity: string; sellable_quantity: string; value_irr: string };
export type Cardex = Position & { entry_id: string; document_date: string; movement_kind: string; direction: string; source_kind: string; source_document_id: string; source_line_id: string; journal_id: string | null; quantity: string; value_irr: string; quantity_balance: string; value_balance_irr: string };
export type StockDocument = Position & {
  id: string; document_type: InventoryDocumentType; direction: InventoryDirection;
  document_date: string; source_document_id: string; source_line_id: string;
  journal_id: string | null; quantity: string; value_irr: string; ownership: string;
};
export type OpenItem = { invoice_id: string; order_id: string | null; branch_id: string | null; counterparty_id: string; counterparty_name: string; invoice_reference: string; invoice_date: string; due_date: string | null; amount_irr: string; settled_irr: string; credited_irr: string; open_irr: string; currency_code: string | null; open_original_amount: string | null; carrying_rate_irr: string | null; days_overdue: number | null; aging_bucket: string };

export const stageTwoApi = {
  stockDocuments: (id: string, query: URLSearchParams, signal?: AbortSignal) =>
    apiRequest<StockDocument[]>(`/api/companies/${id}/inventory/stock-documents?${query}`, { signal }),
  balances: (id: string, query: URLSearchParams, signal?: AbortSignal) =>
    apiRequest<StockBalance[]>(`/api/companies/${id}/inventory/balances?${query}`, { signal }),
  cardex: (id: string, query: URLSearchParams, signal?: AbortSignal) =>
    apiRequest<Cardex[]>(`/api/companies/${id}/inventory/cardex?${query}`, { signal }),
  openItems: (id: string, direction: 'receipt' | 'payment', query: URLSearchParams, signal?: AbortSignal) =>
    apiRequest<OpenItem[]>(`/api/companies/${id}/settlements/${direction}/open-items?${query}`, { signal }),
};
