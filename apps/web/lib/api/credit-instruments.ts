import { apiRequest } from './client';
import type { Direction } from './settlements';

export type CheckStatus = 'registered' | 'outstanding' | 'presented' | 'cleared' | 'returned' | 'cancelled';
export type CheckbookInput = {
  bank_account_id: string; branch_id: string | null; reference: string; first_leaf: number; last_leaf: number;
};
export type Checkbook = CheckbookInput & { id: string };
export type CheckInput = {
  direction: Direction; branch_id: string | null; counterparty_id: string; reference: string; evidence: string;
  instrument_date: string; due_date: string; amount_irr: string; checkbook_id?: string | null; leaf_number?: number | null;
  replaces_check_id?: string | null;
};
export type TreasuryCheck = CheckInput & {
  number?: string | null;
  id: string; status: CheckStatus; settlement_id: string | null; presentment_id: string | null; clearance_id: string | null;
  cancellation_reason: string | null; opening_journal_id: string | null;
};
export type CommitmentKind = 'loan' | 'guarantee_given' | 'guarantee_received';
export type CommitmentStatus = 'registered' | 'active' | 'settled' | 'released';
export type LoanClass = 'short_term' | 'long_term';
export type InstallmentAmounts = { principal_irr: string; interest_irr: string; penalty_irr: string };
export type InstallmentInput = InstallmentAmounts & { due_date: string };
export type InstallmentRecord = { position: number; due_date: string; scheduled: InstallmentAmounts; paid: InstallmentAmounts; remaining: InstallmentAmounts };
export type CommitmentInput = {
  kind: CommitmentKind; counterparty_id: string; branch_id: string | null; document_date: string; maturity_date: string;
  amount_irr: string; reference: string; evidence: string; bank_account_id?: string; loan_class?: LoanClass; installments?: InstallmentInput[];
};
export type Commitment = Omit<CommitmentInput, 'installments' | 'bank_account_id' | 'loan_class'> & {
  id: string; status: CommitmentStatus; bank_account_id: string | null; loan_class: LoanClass | null; installments: InstallmentRecord[];
};
const root = (id: string) => `/api/companies/${encodeURIComponent(id)}/treasury`;
export const creditInstrumentsApi = {
  checks: (id: string, params: URLSearchParams, signal?: AbortSignal) => apiRequest<TreasuryCheck[]>(`${root(id)}/checks?${params}`, { signal }),
  check: (id: string, check: string, signal?: AbortSignal) => apiRequest<TreasuryCheck>(`${root(id)}/checks/${check}`, { signal }),
  registerCheck: (id: string, body: CheckInput, key: string) => apiRequest<TreasuryCheck>(`${root(id)}/checks`, { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  checkbooks: (id: string, signal?: AbortSignal) => apiRequest<Checkbook[]>(`${root(id)}/checkbooks`, { signal }),
  createCheckbook: (id: string, body: CheckbookInput) => apiRequest<Checkbook>(`${root(id)}/checkbooks`, { method: 'POST', body }),
  cancelCheck: (id: string, check: string, reason: string) => apiRequest<TreasuryCheck>(`${root(id)}/checks/${check}/cancel`, { method: 'POST', body: { reason } }),
  commitments: (id: string, params: URLSearchParams, signal?: AbortSignal) => apiRequest<Commitment[]>(`${root(id)}/commitments?${params}`, { signal }),
  commitment: (id: string, item: string, signal?: AbortSignal) => apiRequest<Commitment>(`${root(id)}/commitments/${item}`, { signal }),
  registerCommitment: (id: string, body: CommitmentInput, key: string) => apiRequest<Commitment>(`${root(id)}/commitments`, { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
};
