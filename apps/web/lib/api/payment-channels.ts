import { apiRequest } from './client';

export type ChannelKind = 'pos' | 'gateway';
export type ChannelInput = {
  kind: ChannelKind;
  code: string;
  name: string;
  branch_id: string | null;
  clearing_account_id: string;
};
export type PaymentChannel = ChannelInput & { id: string };
export type ChannelReceipt = {
  id: string;
  journal_id: string;
  journal_version: number;
  journal_position: number;
  receipt_date: string;
  reference: string;
  amount_irr: string;
  allocated_irr: string;
  payout_irr: string;
  adjusted_shortage_irr: string;
  unsettled_irr: string;
  void_reason: string | null;
};
export type PayoutReconciliation = {
  payout_id: string;
  journal_id: string;
  bank_account_id: string;
  payout_date: string;
  reference: string;
  receipt_ids: string[];
  statement_line_ids: string[];
  net_irr: string;
  fee_irr: string;
  gross_irr: string;
  allocated_receipts_irr: string;
  matched_irr: string;
  unmatched_irr: string;
  status: 'unmatched' | 'partial' | 'matched' | 'allocation_difference';
};
const root = (id: string) => `/api/companies/${encodeURIComponent(id)}/treasury/channels`;
const receipts = (id: string, channel: string) => `${root(id)}/${encodeURIComponent(channel)}/receipts`;
export const paymentChannelsApi = {
  list: (id: string, signal?: AbortSignal) => apiRequest<PaymentChannel[]>(root(id), { signal }),
  create: (id: string, body: ChannelInput) => apiRequest<PaymentChannel>(root(id), { method: 'POST', body }),
  receipts: (id: string, channel: string, signal?: AbortSignal) => apiRequest<ChannelReceipt[]>(receipts(id, channel), { signal }),
  register: (id: string, channel: string, body: Pick<ChannelReceipt, 'journal_id'|'journal_version'|'journal_position'|'reference'>) =>
    apiRequest<ChannelReceipt>(receipts(id, channel), { method: 'POST', body }),
  void: (id: string, channel: string, receipt: string, reason: string) =>
    apiRequest<ChannelReceipt>(`${receipts(id, channel)}/${receipt}/void`, { method: 'POST', body: { reason } }),
  reconciliation: (id: string, channel: string, query: URLSearchParams, signal?: AbortSignal) =>
    apiRequest<{ channel_id: string; through_date: string; payouts: PayoutReconciliation[] }>(
      `/api/companies/${encodeURIComponent(id)}/reconciliation/channels/${encodeURIComponent(channel)}/payouts?${query}`, { signal }),
};
