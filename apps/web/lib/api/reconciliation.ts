import { apiRequest } from './client';

export type BankLineStatus = 'unmatched' | 'partial' | 'matched' | 'explained';
export type BankMatch = {
  position: number;
  journal_id: string;
  journal_version: number;
  journal_position: number;
  matched_amount_irr: string;
  note: string | null;
};
export type BankLineInput = {
  bank_account_id: string;
  value_date: string;
  amount_irr: string;
  external_id: string;
  description: string;
};
export type BankLine = BankLineInput & {
  id: string;
  status: BankLineStatus;
  matched_irr: string;
  remaining_irr: string;
  matches: BankMatch[];
  reversed_matches: { match: BankMatch; reason: string; reversed_at: string }[];
  explanation: string | null;
};
export type MatchCandidate = {
  journal_id: string;
  journal_version: number;
  journal_position: number;
  journal_number: string | null;
  journal_date: string;
  suggested_amount_irr: string;
  journal_remaining_irr: string;
  exact_amount: boolean;
  reference_match: boolean;
};

const root = (id: string) => `/api/companies/${encodeURIComponent(id)}/reconciliation/bank-lines`;
const line = (id: string, record: string) => `${root(id)}/${encodeURIComponent(record)}`;

export const reconciliationApi = {
  list: (id: string, query: URLSearchParams, signal?: AbortSignal) =>
    apiRequest<BankLine[]>(`${root(id)}?${query}`, { signal }),
  create: (id: string, body: BankLineInput, key: string) =>
    apiRequest<BankLine>(root(id), { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  suggestions: (id: string, record: string, signal?: AbortSignal) =>
    apiRequest<{ candidates: MatchCandidate[]; truncated: boolean; window_days: number }>(`${line(id, record)}/suggestions`, { signal }),
  match: (id: string, record: string, body: Pick<BankMatch, 'journal_id' | 'journal_version' | 'journal_position'> & { amount_irr: string; note: string | null }) =>
    apiRequest<BankLine>(`${line(id, record)}/matches`, { method: 'POST', body }),
  explain: (id: string, record: string, reason: string) =>
    apiRequest<BankLine>(`${line(id, record)}/explanation`, { method: 'POST', body: { reason } }),
  reverse: (id: string, record: string, position: number, reason: string) =>
    apiRequest<BankLine>(`${line(id, record)}/matches/${position}/reverse`, { method: 'POST', body: { reason } }),
};
