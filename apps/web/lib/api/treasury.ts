import { apiRequest } from './client';

export type InstrumentKind = 'cash_box' | 'bank_account';
export type TransferStage = 'dispatch' | 'receipt';
export type TransferStatus = 'unprepared' | 'dispatch_draft' | 'in_transit' | 'receipt_draft' | 'received' | 'reversed';
export type StageApproval = { version: number; digest: string };
export type TreasuryStage = StageApproval & {
  stage: TransferStage;
  status: 'draft' | 'posted';
  stage_date: string;
  journal_id: string;
  journal_number: string | null;
  evidence: string;
  entries: { account_code: string; account_title: string; side: 'debit' | 'credit'; amount_irr: string }[];
};
export type TransferInput = {
  transfer_date: string;
  branch_id: string | null;
  source_kind: InstrumentKind;
  source_id: string;
  destination_kind: InstrumentKind;
  destination_id: string;
  amount_irr: string;
  reference: string;
  replaces_transfer_id?: string | null;
};
export type TreasuryTransfer = TransferInput & {
  number?: string | null;
  id: string;
  source_name: string;
  destination_name: string;
  status: TransferStatus;
  dispatch: TreasuryStage | null;
  receipt: TreasuryStage | null;
  replaces_transfer_id: string | null;
  posted_reversal_id: string | null;
};
export type TransferReversal = {
  id: string;
  transfer_id: string;
  document_date: string;
  reason: string;
  dispatch_reversal: TreasuryStage;
  receipt_reversal: TreasuryStage;
};
export type TransitReport = {
  through_date: string;
  branch_id: string | null;
  total_irr: string;
  transfers: {
    id: string;
    branch_id: string | null;
    source_id: string;
    destination_id: string;
    reference: string;
    dispatch_date: string;
    amount_irr: string;
  }[];
};

const root = (id: string) => `/api/companies/${encodeURIComponent(id)}/treasury-transfers`;
const record = (id: string, transfer: string) => `${root(id)}/${encodeURIComponent(transfer)}`;
const approval = ({ version, digest }: TreasuryStage): StageApproval => ({ version, digest });

export const treasuryApi = {
  list: (id: string, signal?: AbortSignal) => apiRequest<TreasuryTransfer[]>(root(id), { signal }),
  get: (id: string, transfer: string, signal?: AbortSignal) =>
    apiRequest<TreasuryTransfer>(record(id, transfer), { signal }),
  create: (id: string, body: TransferInput, key: string) =>
    apiRequest<TreasuryTransfer>(root(id), { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  prepare: (id: string, transfer: string, stage: TransferStage, body: { version: number | null; evidence: string; stage_date: string | null }) =>
    apiRequest<TreasuryTransfer>(`${record(id, transfer)}/${stage}`, { method: 'PUT', body }),
  post: (id: string, transfer: string, stage: TreasuryStage) =>
    apiRequest<TreasuryTransfer>(`${record(id, transfer)}/${stage.stage}/post`, { method: 'POST', body: approval(stage) }),
  reversals: (id: string, transfer: string, signal?: AbortSignal) =>
    apiRequest<TransferReversal[]>(`${record(id, transfer)}/reversals`, { signal }),
  prepareReversal: (id: string, transfer: string, body: { document_date: string; reason: string }, key: string) =>
    apiRequest<TransferReversal>(`${record(id, transfer)}/reversals`, { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  postReversal: (id: string, transfer: string, reversal: TransferReversal) =>
    apiRequest<TransferReversal>(`${record(id, transfer)}/reversals/${reversal.id}/post`, {
      method: 'POST', body: { dispatch: approval(reversal.dispatch_reversal), receipt: approval(reversal.receipt_reversal) },
    }),
  inTransit: (id: string, date: string, branch: string, signal?: AbortSignal) => {
    const query = new URLSearchParams({ through_date: date });
    if (branch) query.set('branch_id', branch);
    return apiRequest<TransitReport>(`/api/companies/${encodeURIComponent(id)}/treasury/in-transit?${query}`, { signal });
  },
};
