import { apiRequest } from './client';
import type { Role } from './types';
import type { DeliveryChannel } from './report-delivery';

export type WorkKind = 'cash_floor' | 'negative_cash' | 'inventory_difference' | 'bank_difference' | 'journal_draft' | 'close_blocker' | 'collection_due' | 'collection_followup' | 'payment_due';
export type WorkStatus = 'open' | 'in_progress' | 'resolved';
export type WorkSource = { kind: WorkKind; as_of?: string | null; source_id?: string | null };
export type WorkEvidence = {
  source: WorkSource; expected_irr: string | null; financial_basis: string; source_version: string;
  branch_scope: string[] | null; confidential_scope: boolean; source_path: string; fiscal_year?: number | null;
};
export type WorkEvent = {
  version: number; owner_membership_id: string; due_on: string; status: WorkStatus; note: string;
  observed_irr: string | null; difference_irr: string | null; actor_id: string; created_at: string;
};
export type WorkCase = { id: string; evidence: WorkEvidence; current: WorkEvent };
export type WorkAssignment = Pick<WorkEvent, 'owner_membership_id' | 'due_on' | 'note'>;
export type ApprovalTier = { minimum_debit_irr: string; approver_role: Role; approver_membership_id: string };
export type FinanceAction =
  | { action: 'journal_draft'; source_journal_id: string }
  | { action: 'case_reminder'; case_id: string }
  | { action: 'case_assignment'; case_id: string; owner_membership_id: string; minimum_impact_irr: string }
  | { action: 'collection_reminder' | 'payment_reminder'; invoice_id: string; owner_membership_id: string }
  | { action: 'journal_approval_routing'; journal_id: string; version: number; digest: string; review_due_on: string; tiers: ApprovalTier[] }
  | { action: 'report_delivery'; report_id: string; version: number; digest: string; recipient_membership_id: string; channel: DeliveryChannel };
export type AutomationRule = { id: string; version: number; enabled: boolean; first_run_at: string; interval_days: number | null; action: FinanceAction };
export type AutomationRun = { due_at: string; version: number; status: string; outcome: string; record_id: string | null };
export type AutomationSummary = AutomationRule & { last_run: AutomationRun | null };
export type AutomationDefinition = { request_key: string; first_run_at: string; interval_days: number | null; action: FinanceAction };

const work = (id: string) => `/api/companies/${id}/finance-work`;
const automation = (id: string) => `/api/companies/${id}/finance-automation`;
export const financeWorkApi = {
  list(id: string, query: { offset?: number; limit?: number; mine?: boolean; status?: WorkStatus | ''; kind?: WorkKind | '' }, signal?: AbortSignal) {
    const params = new URLSearchParams({ offset: String(query.offset ?? 0), limit: String(query.limit ?? 50) });
    if (query.mine) params.set('mine', 'true');
    if (query.status) params.set('status', query.status);
    if (query.kind) params.set('kind', query.kind);
    return apiRequest<WorkCase[]>(`${work(id)}?${params}`, { signal });
  },
  detail: (id: string, caseId: string, signal?: AbortSignal) => apiRequest<WorkCase>(`${work(id)}/${caseId}`, { signal }),
  preview: (id: string, source: WorkSource, signal?: AbortSignal) => apiRequest<WorkEvidence>(`${work(id)}/preview`, { method: 'POST', body: source, signal }),
  create: (id: string, body: WorkAssignment & { source: WorkSource; request_key: string; reviewed_source_version: string }) =>
    apiRequest<WorkCase>(work(id), { method: 'POST', body }),
  update: (id: string, record: WorkCase, body: WorkAssignment & { status: WorkStatus; observed_irr: string | null }) =>
    apiRequest<WorkCase>(`${work(id)}/${record.id}`, { method: 'PUT', body: { ...body, version: record.current.version } }),
  history: (id: string, caseId: string, signal?: AbortSignal) => apiRequest<WorkEvent[]>(`${work(id)}/${caseId}/history`, { signal }),
};
export const automationApi = {
  list: (id: string, offset: number, signal?: AbortSignal) => apiRequest<AutomationSummary[]>(`${automation(id)}?offset=${offset}&limit=50`, { signal }),
  detail: (id: string, ruleId: string, signal?: AbortSignal) => apiRequest<AutomationRule>(`${automation(id)}/${ruleId}`, { signal }),
  create: (id: string, body: AutomationDefinition) => apiRequest<AutomationRule>(automation(id), { method: 'POST', body }),
  cancel: (id: string, rule: AutomationRule) => apiRequest<AutomationRule>(`${automation(id)}/${rule.id}/cancel`, { method: 'POST', body: { version: rule.version } }),
  history: (id: string, ruleId: string, signal?: AbortSignal) => apiRequest<AutomationRun[]>(`${automation(id)}/${ruleId}/history`, { signal }),
};
