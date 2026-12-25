import { apiRequest } from './client';
import type { DisplayUnit } from './company';
import type { WorkbookKind } from './workbooks';

export type JournalKind = 'manual' | 'opening' | 'closing' | 'template' | 'reversal' | 'replacement';
export type JournalStatus = 'draft' | 'posted';
export type JournalSide = 'debit' | 'credit';
export type JournalLineInput = {
  account_id: string;
  side: JournalSide;
  amount: string;
  unit: 'rial' | 'toman';
  detail1_id?: string | null;
  detail2_id?: string | null;
  project_id?: string | null;
  cost_center_id?: string | null;
  sales_channel_id?: string | null;
  description?: string;
};

export type JournalLine = JournalLineInput & {
  position: number;
  amount_irr: string;
  account_code: string;
  account_title: string;
  detail1_label?: string | null;
  detail2_label?: string | null;
  project_label?: string | null;
  cost_center_label?: string | null;
  sales_channel_label?: string | null;
};

export type JournalReplacementInput = { description: string; lines: JournalLineInput[] };

type JournalReplacement = {
  description: string;
  lines: JournalLine[];
  total_debit_irr: string;
  total_credit_irr: string;
};

export type PeriodAdjustmentKind = 'expense_accrual' | 'income_accrual' | 'provision' | 'period_adjustment' | 'prepayment_recognition';
type PeriodAdjustmentInput = {
  kind: PeriodAdjustmentKind;
  source_reference: string;
  basis: string;
  reason: string;
  covered_from: string;
  covered_through: string;
  source_journal_id: string | null;
  source_version: number | null;
  source_position: number | null;
};
export type PeriodAdjustment = PeriodAdjustmentInput & {
  source_digest: string | null;
  source_amount_irr: string | null;
  recognized_irr: string | null;
};

export const journalPageSize = 25;

export type JournalSummary = Pick<Journal, 'id' | 'number' | 'provisional_number' | 'status' |
  'kind' | 'document_date' | 'display_unit' | 'total_debit_irr'>;

export type Journal = {
  opening_from_records?: boolean;
  id: string;
  provisional_number: string;
  number: string | null;
  source_number?: string | null;
  version: number;
  digest: string;
  status: JournalStatus;
  kind: JournalKind;
  document_date: string;
  fiscal_year: number;
  branch_id: string | null;
  description: string;
  adjustment?: PeriodAdjustment | null;
  display_unit: DisplayUnit;
  settings_version: number;
  policy_version: string;
  source_id: string | null;
  source_kind: WorkbookKind | null;
  branch_inventory_transfer?:boolean;
  promotional_inventory_issue?:boolean;
  purchase_transit_arrival?:boolean;
  linked_purchase_cost?:boolean;
  purchase_cost_reclassification?:boolean;
  purchase_receipt: boolean;
  purchase_invoice: boolean;
  sales_dispatch: boolean;
  sales_invoice: boolean;
  template_origin_id: string | null;
  correction_reason: string | null;
  prior_year_treatment: PriorYearTreatment | null;
  treatment_reason: string | null;
  lines: JournalLine[];
  total_debit_irr: string;
  total_credit_irr: string;
  reverses_id: string | null;
  replaces_id: string | null;
  reversal_id: string | null;
  replacement_id: string | null;
  replacement: JournalReplacement | null;
  posted_at: string | null;
};

export type JournalInput = JournalReplacementInput & { document_date: string; branch_id: string | null };
export type PriorYearTreatment = 'prior_period_adjustments' | 'current_profit_loss';
type CorrectionInput = {
  document_date: string;
  reason: string;
  replacement: JournalReplacementInput | null;
  prior_year_treatment: PriorYearTreatment | null;
  treatment_reason: string | null;
};
export type LedgerTrialRow = {
  account_id: string;
  account_code: string;
  account_title: string;
  normal_balance: 'debit' | 'credit' | 'either';
  is_memorandum: boolean;
  opening_debit_irr: string;
  opening_credit_irr: string;
  debit_irr: string;
  credit_irr: string;
  closing_debit_irr: string;
  closing_credit_irr: string;
};
export type LedgerActivityRow = {
  journal_id: string;
  number: string;
  document_date: string;
  kind: JournalKind;
  branch_id: string | null;
  position: number;
  account_id: string;
  account_code: string;
  account_title: string;
  side: JournalSide;
  amount_irr: string;
  detail1_id: string | null;
  detail2_id: string | null;
  project_id: string | null;
  cost_center_id: string | null;
  sales_channel_id: string | null;
  description: string;
};
export type LedgerResult<T> = {
  fiscal_year: number | null;
  start_date: string;
  end_date: string;
  display_unit: DisplayUnit;
  settings_version: number;
  policy_version: string;
  coverage_limited: boolean;
  coverage_reasons: ('branch_scope' | 'confidential_scope' | 'missing_period')[];
  rows: T[];
};

export type LedgerDimension = 'branch' | 'project' | 'cost_center' | 'sales_channel';
export type LedgerDimensionRow = { dimension_id: string | null; dimension_label: string | null; debit_irr: string; credit_irr: string };
export type LedgerBasis = { fiscal_year: string } | { start_date: string; end_date: string };

export function ledgerQuery(basis: LedgerBasis, params: Record<string, string> = {}) {
  return new URLSearchParams({ ...basis, ...params }).toString();
}

const company = (id: string) => `/api/companies/${encodeURIComponent(id)}`;
const journals = (id: string) => `${company(id)}/journals`;
const record = (id: string, journal: string) => `${journals(id)}/${encodeURIComponent(journal)}`;

export type OpeningReviewRow = {
  record_id: string;
  kind: 'bank_account' | 'cash_box' | 'counterparty';
  code: string;
  name: string;
  branch_id: string | null;
  branch_name: string | null;
  field: 'balance_irr' | 'receivable_irr' | 'payable_irr';
  amount_irr: string;
  side: JournalSide;
  reference: string;
  account_code: string | null;
  account_title: string | null;
  issue: 'inactive' | 'currency' | 'mapping' | null;
};
export type OpeningReview = {
  rows: OpeningReviewRow[];
  token: string | null;
  editable: boolean;
  limited: boolean;
};

type JournalFilters = { year?: number; status?: JournalStatus; search?: string; offset: number; limit: number };

function journalQuery(filters: JournalFilters) {
  const query = new URLSearchParams({ offset: String(filters.offset), limit: String(filters.limit) });
  if (filters.year) query.set('fiscal_year', String(filters.year));
  if (filters.status) query.set('status', filters.status);
  if (filters.search) query.set('search', filters.search);
  return query;
}

export const journalsApi = {
  list(id: string, filters: JournalFilters, signal?: AbortSignal) {
    return apiRequest<Journal[]>(`${journals(id)}?${journalQuery(filters)}`, { signal });
  },
  summaries(id: string, filters: JournalFilters, signal?: AbortSignal) {
    return apiRequest<JournalSummary[]>(`${journals(id)}/summaries?${journalQuery(filters)}`, { signal });
  },
  get: (id: string, journal: string, signal?: AbortSignal) =>
    apiRequest<Journal>(record(id, journal), { signal }),
  create: (id: string, body: JournalInput & { request_key: string; kind: 'manual' | 'template' }) =>
    apiRequest<Journal>(journals(id), { method: 'POST', body }),
  openingInputs: (id: string, year: number, signal?: AbortSignal) =>
    apiRequest<OpeningReview>(`${journals(id)}/opening-balances/${year}/inputs`, { signal }),
  createInitialOpening: (id: string, fiscalYear: number, body: Omit<JournalInput, 'document_date'> & { request_key: string; zero_balance_confirmed?: boolean; opening_inputs_token?: string; opening_line_branches?: (string | null)[] }) =>
    apiRequest<Journal>(`${journals(id)}/opening-balances/${fiscalYear}`, { method: 'POST', body }),
  update: (id: string, journal: string, body: JournalInput & { version: number }) =>
    apiRequest<Journal>(record(id, journal), { method: 'PUT', body }),
  copyAsTemplate: (id: string, journal: string, requestKey: string) =>
    apiRequest<Journal>(`${record(id, journal)}/copy-as-template`, { method: 'POST', body: { request_key: requestKey } }),
  post: (id: string, journal: Pick<Journal, 'id' | 'version' | 'digest'>) =>
    apiRequest<Journal>(`${record(id, journal.id)}/post`, {
      method: 'POST', body: { version: journal.version, digest: journal.digest },
    }),
  correct: (id: string, journal: Pick<Journal, 'id' | 'version' | 'digest'>, body: CorrectionInput & { request_key: string }) =>
    apiRequest<Journal>(`${record(id, journal.id)}/corrections`, {
      method: 'POST', body: { ...body, version: journal.version, digest: journal.digest },
    }),
  editCorrection: (id: string, journal: string, body: CorrectionInput & { version: number }) =>
    apiRequest<Journal>(`${record(id, journal)}/correction`, { method: 'PUT', body }),
  versions: (id: string, journal: string, signal?: AbortSignal) =>
    apiRequest<number[]>(`${record(id, journal)}/versions`, { signal }),
  version: (id: string, journal: string, version: number, signal?: AbortSignal) =>
    apiRequest<Journal>(`${record(id, journal)}/versions/${version}`, { signal }),
  trialBalance: (id: string, basis: LedgerBasis, filters: Record<string, string>, signal?: AbortSignal) =>
    apiRequest<LedgerResult<LedgerTrialRow>>(`${company(id)}/ledger/trial-balance?${ledgerQuery(basis, filters)}`, { signal }),
  activity(id: string, basis: LedgerBasis, filters: Record<string, string>, signal?: AbortSignal) {
    return apiRequest<LedgerResult<LedgerActivityRow>>(`${company(id)}/ledger/activity?${ledgerQuery(basis, filters)}`, { signal });
  },
  dimensions: (id: string, basis: LedgerBasis, dimension: LedgerDimension, filters: Record<string, string>, signal?: AbortSignal) =>
    apiRequest<LedgerResult<LedgerDimensionRow>>(
      `${company(id)}/ledger/dimension-balances?${ledgerQuery(basis, { ...filters, dimension })}`, { signal },
    ),
};
