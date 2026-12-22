import { apiRequest } from './client';
import type { LedgerActivityRow, LedgerTrialRow } from './journals';
import type { InstrumentKind, StageApproval, TreasuryStage } from './treasury';

export type CashOperationKind = 'cash_count' | 'bank_fee' | 'petty_funding' | 'petty_expense' | 'petty_return';
export type CheckEventKind = 'check_presentment' | 'check_clearance';
export type CommitmentEventKind = 'loan_draw' | 'loan_payment' | 'guarantee_record' | 'guarantee_release';
export type ChannelEventKind = 'channel_payout' | 'channel_shortage' | 'channel_overage';
export type TreasuryDocumentKind = CashOperationKind | CheckEventKind | CommitmentEventKind | ChannelEventKind;
export type TreasuryDocumentStatus = 'recorded' | 'balanced' | 'draft' | 'posted' | 'reversed';
export type DocumentInput = {
  kind: TreasuryDocumentKind;
  scope_id: string;
  branch_id: string | null;
  document_date: string;
  reference: string;
  evidence: string;
  amount_irr: string;
  instrument_kind?: InstrumentKind;
  instrument_id?: string;
  counter_account_id?: string;
  installment_position?: number;
  principal_irr?: string;
  interest_irr?: string;
  penalty_irr?: string;
  interest_account_id?: string;
  penalty_account_id?: string;
  fee_irr?: string;
  allocations?: Record<string, string>;
};
export type TreasuryDocument = Pick<DocumentInput, 'scope_id' | 'branch_id' | 'document_date' | 'reference' | 'evidence'> & {
  number?: string | null;
  id: string;
  kind: TreasuryDocumentKind;
  payload: {
    amount_irr: string;
    book_irr?: string | null;
    difference_irr?: string | null;
    instrument_id?: string;
    instrument_kind?: InstrumentKind;
    counter_account_id?: string;
    installment_position?: number;
    principal_irr?: string;
    interest_irr?: string;
    penalty_irr?: string;
    fee_irr?: string;
    allocations?: Record<string, string>;
  };
  status: TreasuryDocumentStatus;
  journal_id: string | null;
  journal_version: number | null;
  journal_digest: string | null;
  entries: TreasuryStage['entries'];
  reversal_id: string | null;
};
export type DocumentReversal = StageApproval & {
  id: string;
  document_id: string;
  document_date: string;
  reason: string;
  posted: boolean;
  entries: TreasuryStage['entries'];
};
export type ActivityInstrument = InstrumentKind | 'employee';
export type InstrumentActivity = {
  instrument_id: string;
  instrument_kind: ActivityInstrument;
  currency_code: string;
  basis: {
    start_date: string;
    end_date: string;
    coverage_limited: boolean;
    coverage_reasons: ('branch_scope' | 'confidential_scope' | 'missing_period')[];
  };
  ledger_position: LedgerTrialRow | null;
  rows: LedgerActivityRow[];
};
const root = (id: string) => `/api/companies/${encodeURIComponent(id)}/treasury`;
const documents = (id: string) => `${root(id)}/documents`;
const record = (id: string, document: string) => `${documents(id)}/${encodeURIComponent(document)}`;

export const treasuryDocumentsApi = {
  list: (id: string, kind: CashOperationKind, signal?: AbortSignal) =>
    apiRequest<TreasuryDocument[]>(`${documents(id)}?kind=${kind}`, { signal }),
  forScope: (id: string, scope: string, signal?: AbortSignal) =>
    apiRequest<TreasuryDocument[]>(`${documents(id)}?scope_id=${encodeURIComponent(scope)}`, { signal }),
  get: (id: string, document: string, signal?: AbortSignal) => apiRequest<TreasuryDocument>(record(id, document), { signal }),
  create: (id: string, body: DocumentInput, key: string) =>
    apiRequest<TreasuryDocument>(documents(id), { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  prepare: (id: string, document: string, body: { version: number | null; counter_account_id?: string }) =>
    apiRequest<TreasuryDocument>(`${record(id, document)}/prepare`, { method: 'PUT', body }),
  post: (id: string, document: string, approval: StageApproval) =>
    apiRequest<TreasuryDocument>(`${record(id, document)}/post`, { method: 'POST', body: approval }),
  reversals: (id: string, document: string, signal?: AbortSignal) =>
    apiRequest<DocumentReversal[]>(`${record(id, document)}/reversals`, { signal }),
  prepareReversal: (id: string, document: string, body: { document_date: string; reason: string }, key: string) =>
    apiRequest<DocumentReversal>(`${record(id, document)}/reversals`, { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  postReversal: (id: string, document: string, reversal: DocumentReversal) =>
    apiRequest<DocumentReversal>(`${record(id, document)}/reversals/${reversal.id}/post`, {
      method: 'POST', body: { version: reversal.version, digest: reversal.digest },
    }),
  allActivity: (id:string, kind:ActivityInstrument, query:URLSearchParams, signal?:AbortSignal) =>
    apiRequest<InstrumentActivity[]>(`${root(id)}/activity/${kind}?${query}`, {signal}),
  activity: (id: string, kind: ActivityInstrument, instrument: string, query: URLSearchParams, signal?: AbortSignal) =>
    apiRequest<InstrumentActivity>(`${root(id)}/activity/${kind}/${encodeURIComponent(instrument)}?${query}`, { signal }),
};
