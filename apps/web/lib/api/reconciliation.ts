import type { Journal } from './journals';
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
  date_distance_days?: number;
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


export type AssistedBankAnalysis = {
  statement_line_id: string; status: BankLineStatus; remaining_irr: string;
  candidates: { candidates: MatchCandidate[]; truncated: boolean; window_days: number };
  likely_cause: 'possible_channel_payout' | 'existing_ledger_candidate' | 'possible_bank_fee' | null;
  evidence: string[];
  proposal: { document_date: string | null; branch_id: string | null; description: string;
    lines: { account_id: string; side: 'debit' | 'credit'; amount: string; unit: 'rial' | 'toman'; detail1_id: string | null }[] } | null;
  proposal_digest: string | null;
  channel_evidence: { channel_id: string; date_distance_days: number; source_path: string; payout: {
    payout_id: string; journal_id: string; bank_account_id: string; payout_date: string; reference: string;
    receipt_ids: string[]; statement_line_ids: string[]; net_irr: string; fee_irr: string; gross_irr: string;
    allocated_receipts_irr: string; matched_irr: string; unmatched_irr: string; status: string;
  } }[];
  match_path: string | null;
  match_input: { journal_id: string; journal_version: number; journal_position: number; amount_irr: string; note: string | null } | null;
  policy_version: string;
};

const root = (id: string) => `/api/companies/${encodeURIComponent(id)}/reconciliation/bank-lines`;
const line = (id: string, record: string) => `${root(id)}/${encodeURIComponent(record)}`;

export const reconciliationApi = {
  analyze: (id: string, record: string, signal?: AbortSignal) =>
    apiRequest<AssistedBankAnalysis>(`/api/companies/${id}/reconciliation/assisted/bank-lines/${record}`, { signal }),
  prepareAssisted: (id: string, record: string, digest: string) =>
    apiRequest<Journal>(`/api/companies/${id}/reconciliation/assisted/bank-lines/${record}/prepare`, { method: 'POST', body: { digest } }),
  get: (id: string, record: string, signal?: AbortSignal) => apiRequest<BankLine>(line(id, record), { signal }),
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

export type DirectionalAmounts = { deposits_irr: string; withdrawals_irr: string };
export type BankAccountStatus = {
  bank_account_id: string; code: string; name: string; branch_id: string | null; currency_code: string | null; is_active: boolean;
  statement_status: 'unsupported_currency' | 'no_statement_lines' | 'open_items' | 'explained_items' | 'recorded_lines_matched';
  statement_activity: { first_value_date: string; last_value_date: string; oldest_open_value_date: string | null; line_count: number; matched_line_count: number; partial_line_count: number; unmatched_line_count: number; explained_line_count: number; recorded: DirectionalAmounts; matched: DirectionalAmounts; open: DirectionalAmounts; explained: DirectionalAmounts } | null;
  balance_limitation: 'missing_verified_balance_anchor' | 'unsupported_currency'; verified_balance_irr: string | null; verified_balance_date: string | null;
};
export type ReconciliationDifference = {
  document_date: string; branch_id: string | null; journal_id: string | null; source_document_ids: string[];
  ledger_irr: string; difference_irr: string; stock_irr?: string; subledger_irr?: string; counterparty_id?: string | null;
};
export type LedgerReconciliation = {
  through_date: string; branch_id: string | null; status: 'matched' | 'differences' | 'no_activity' | 'missing_trade_account' | 'missing_inventory_account';
  coverage_limits: string[]; stock_irr?: string; subledger_irr?: string; ledger_irr: string | null; difference_irr: string | null;
  control_account_ids: string[]; discrepancy_count: number; differences: ReconciliationDifference[]; policy_version: number;
};
export type ReconciliationKind = 'inventory' | 'receipt' | 'payment';
const reconciliationRoot = (id: string) => `/api/companies/${encodeURIComponent(id)}/reconciliation`;
export const reconciliationReportsApi = {
  bankStatus: (id: string, date: string, account: string, signal?: AbortSignal) => {
    const query = new URLSearchParams({ through_value_date: date });
    if (account) query.set('bank_account_id', account);
    return apiRequest<{ through_value_date: string; accounts: BankAccountStatus[] }>(`${reconciliationRoot(id)}/bank-account-status?${query}`, { signal });
  },
  ledger: (id: string, kind: ReconciliationKind, date: string, branch: string, party: string, offset: number, signal?: AbortSignal) => {
    const query = new URLSearchParams({ through_date: date, offset: String(offset), limit: '50' });
    if (branch) query.set('branch_id', branch);
    if (party && kind !== 'inventory') query.set('counterparty_id', party);
    const path = kind === 'inventory' ? 'inventory-ledger' : `counterparty-ledger/${kind}`;
    return apiRequest<LedgerReconciliation>(`${reconciliationRoot(id)}/${path}?${query}`, { signal });
  },
};
