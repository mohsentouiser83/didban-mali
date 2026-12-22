import { apiRequest } from './client';
import type { Journal, JournalLine, LedgerTrialRow, PeriodAdjustment } from './journals';

export type CloseControl = 'inventory' | 'receivables' | 'payables' | 'bank' | 'cash' | 'checks' | 'notes_receivable' | 'notes_in_collection' | 'notes_payable' | 'payroll' | 'fixed_assets' | 'tax' | 'goods_received_not_invoiced' | 'unbilled_sales' | 'cash_in_transit' | 'pending_corrections';
export type CloseCheck = {
  control: CloseControl; status: 'matched' | 'differences' | 'no_activity' | 'attention' | 'incomplete';
  open_items: number | null; ledger_irr: string | null; subledger_irr: string | null; difference_irr: string | null;
  coverage_limits: string[]; evidence_ids: string[]; evidence_key: string | null; case_id: string | null;
  case_version: number | null; owner_membership_id: string | null;
};
export type CloseEvidence = { through_date: string; controls: CloseCheck[] };
export type CloseReadiness = CloseEvidence & { fiscal_year: number; period_version: number; period_locked: boolean };
export type CloseCaseEvent = { version: number; owner_membership_id: string; status: 'open' | 'resolved'; note: string; actor_id: string; created_at: string };
export type CloseCase = { id: string; fiscal_year: number; control: CloseControl; evidence_key: string; description: string; created_by: string; created_at: string; current: CloseCaseEvent };
export type Carryforward = { closing_journal_id: string; opening_journal_id: string | null; source_year: number; target_year: number; created_at: string };
export type PackageSummary = { fiscal_year: number; version: number; period_version: number; digest: string; created_by: string; created_at: string; approval: { approved_digest: string; approved_by: string; membership_id: string; role: string | null; permission_source: string; approved_at: string } | null };
export type Position = { current_assets_irr: string; noncurrent_assets_irr: string; total_assets_irr: string; current_liabilities_irr: string; noncurrent_liabilities_irr: string; total_liabilities_irr: string; booked_equity_irr: string; unclosed_result_irr: string; total_equity_irr: string };
export type JournalReference = { journal_id: string; version: number; digest: string; document_date: string; number: string | null; posted_at: string | null; posted_by: string | null; approval: Record<string, unknown> | null };
export type EvidenceCategory = 'opening' | 'closing' | 'adjustment' | 'activity';
export type PackageJournal = JournalReference & { category: EvidenceCategory; kind: string; branch_id: string | null; description: string; reverses_id: string | null; replaces_id: string | null };
export type PackageJournalDetail = PackageJournal & { lines: JournalLine[]; adjustment: PeriodAdjustment | null; correction_reason: string | null };
type LockEvidence = { version: number; reason: string; actor_id: string; recorded_at: string };
export type ClosePackage = PackageSummary & { snapshot: {
  start_date: string; end_date: string; coverage_limits: string[]; journal_manifest_digest: string; source_counts: Record<EvidenceCategory, number>;
  closing_locks: { annual: LockEvidence; months: (LockEvidence & { month: number })[] };
  close_evidence: { closing: JournalReference; opening: JournalReference | null; target_year: number; source_basis_digest: string; reconciliation: CloseEvidence } | null;
  discrepancies: { case_id: string; control: CloseControl; version: number; evidence_key: string; description: string; owner_membership_id: string; status: 'open' | 'resolved'; note: string; actor_id: string; recorded_at: string }[];
  statements: { basis: string; unit: 'IRR'; settings_version: number; trial_balance: LedgerTrialRow[]; financial_position: { opening: Position; closing: Position }; profit_and_loss: { revenue_irr: string; cost_of_sales_irr: string; gross_profit_irr: string; net_expenses_irr: string; profit_or_loss_irr: string; accounts: { account_id: string; account_code: string; account_title: string; contribution_to_profit_irr: string }[] }; equity_rollforward: { opening_irr: string; closing_irr: string; change_irr: string }; cash_and_bank_rollforward: { opening_irr: string | null; closing_irr: string | null; change_irr: string | null; coverage_limits: string[] } };
  comparative: { fiscal_year: number; version: number; digest: string; financial_position: Position; profit_or_loss_irr: string } | null;
} };
const root = (id: string) => `/api/companies/${id}/periods`;
const base = (id: string, year: number) => `${root(id)}/${year}`;
const packages = (id: string, year: number) => `${base(id, year)}/close-packages`;
const pagination = (offset: number) => `offset=${offset}&limit=50`;
export const closeApi = {
  readiness: (id: string, year: number, signal?: AbortSignal) => apiRequest<CloseReadiness>(`${base(id, year)}/close-readiness`, { signal }),
  carryforwards: (id: string, year: number, signal?: AbortSignal) => apiRequest<Carryforward[]>(`${base(id, year)}/carryforwards`, { signal }),
  draft: (id: string, year: number, reason: string, request_key: string) => apiRequest<Journal>(`${base(id, year)}/closing-draft`, { method: 'POST', body: { reason, request_key } }),
  evidence: (id: string, year: number, journal: string, signal?: AbortSignal) => apiRequest<CloseEvidence>(`${base(id, year)}/closing-evidence/${journal}`, { signal }),
  cases: (id: string, year: number, offset: number, signal?: AbortSignal) => apiRequest<CloseCase[]>(`${base(id, year)}/close-cases?${pagination(offset)}`, { signal }),
  createCase: (id: string, year: number, body: { control: CloseControl; owner_membership_id: string; evidence_key: string; description: string }) => apiRequest<CloseCase>(`${base(id, year)}/close-cases`, { method: 'POST', body }),
  reviewCase: (id: string, caseId: string, body: Pick<CloseCaseEvent, 'version' | 'owner_membership_id' | 'status' | 'note'>) => apiRequest<CloseCase>(`${root(id)}/close-cases/${caseId}/review`, { method: 'POST', body }),
  history: (id: string, caseId: string, signal?: AbortSignal) => apiRequest<CloseCaseEvent[]>(`${root(id)}/close-cases/${caseId}/history`, { signal }),
  packages: (id: string, year: number, offset: number, signal?: AbortSignal) => apiRequest<PackageSummary[]>(`${packages(id, year)}?${pagination(offset)}`, { signal }),
  package: (id: string, year: number, version: number, signal?: AbortSignal) => apiRequest<ClosePackage>(`${packages(id, year)}/${version}`, { signal }),
  createPackage: (id: string, year: number, period_version: number, request_key: string) => apiRequest<ClosePackage>(packages(id, year), { method: 'POST', body: { period_version, request_key } }),
  approvePackage: (id: string, year: number, version: number, digest: string) => apiRequest<ClosePackage>(`${packages(id, year)}/${version}/approve`, { method: 'POST', body: { digest } }),
  journals: (id: string, year: number, version: number, category: EvidenceCategory | '', account: string, offset: number, signal?: AbortSignal) => apiRequest<PackageJournal[]>(`${packages(id, year)}/${version}/journals?${pagination(offset)}${category ? `&category=${category}` : ''}${account ? `&account_id=${encodeURIComponent(account)}` : ''}`, { signal }),
  journal: (id: string, year: number, version: number, journal: string, signal?: AbortSignal) => apiRequest<PackageJournalDetail>(`${packages(id, year)}/${version}/journals/${journal}`, { signal }),
  filingWorkbook: (id: string, year: number, version: number, file: File, start: string, end: string) => apiRequest<Blob>(`${packages(id, year)}/${version}/commercial-books/filing-workbook?${new URLSearchParams({ start_date: start, end_date: end })}`, { method: 'POST', body: file, responseType: 'blob' }),
  commercialBooks: (id: string, year: number, version: number) => `${packages(id, year)}/${version}/commercial-books/accounting-workbook`,
};
