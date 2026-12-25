import { apiRequest } from './client';
import type { WidgetChart } from '../report-widget-catalog';
import type { StandardReport, StandardReportRow } from './standard-reports';

export type StudioPeriod = { fiscal_year: number | null; start_date?: string | null; end_date?: string | null; branch_id?: string | null };
export const amountKeys = ['opening_irr', 'change_irr', 'closing_irr'] as const;
export type StudioAmount = typeof amountKeys[number];
export type StudioDimension = 'label' | 'reference' | 'document_date' | 'status' | 'branch_id' | 'account_id';
export type StudioFormula = { left: StudioAmount; right: StudioAmount; operation: 'add' | 'subtract'; output: StudioAmount };
export type StudioWidget = {
  title: string;
  chart: WidgetChart;
  section: number;
  columns: StudioAmount[];
  branch_ids: string[];
  status: string | null;
  group_by: StudioDimension | null;
  pivot_by: StudioDimension | null;
  formula: StudioFormula | null;
  source?: string | null;
  placement?: { row: number; column: number; row_span: number; column_span: number } | null;
  branch_regions?: Record<string, string>;
};
export type StudioDefinition = {
  title: string;
  source: string;
  period: StudioPeriod;
  visibility: 'personal' | 'shared';
  presentation: 'report' | 'dashboard';
  mode: 'fixed' | 'live';
  widgets: StudioWidget[];
  default_for_profiles: string[];
};
export type StudioSummary = { id: string; version: number; title: string; presentation: string; mode: string; access_default: boolean; can_delete: boolean; can_edit: boolean };
export type StudioChartPoint = {
  label: string;
  series: string | null;
  document_date: string | null;
  interval_end_date?: string | null;
  geographic_region?: string | null;
  values_irr: Partial<Record<StudioAmount, string | null>>;
  source_id?: string | null;
};
export type StudioDataset = {
  chart: WidgetChart;
  title: string;
  status: 'ready' | 'partial' | 'empty' | 'incompatible';
  basis: StandardReport['basis'];
  source_version: string;
  measures: { key: StudioAmount; label: string }[];
  points: StudioChartPoint[];
  limitations: string[];
};
export type StudioSaved = { id: string; version: number; digest: string; definition: StudioDefinition; report: StandardReport; approved_by: string | null; can_edit: boolean };

const path = (id: string) => `/api/companies/${encodeURIComponent(id)}/report-studio`;
const record = (id: string, reportId: string) => `${path(id)}/${encodeURIComponent(reportId)}`;
const versionPath = (id: string, reportId: string, version: number) => `${record(id, reportId)}/versions/${version}`;

export const studioApi = {
  list: (id: string, signal?: AbortSignal) => apiRequest<StudioSummary[]>(path(id), { signal }),
  archive: (id: string, reportId: string, version: number) => apiRequest<boolean>(record(id, reportId) + "?version=" + version, { method: "DELETE" }),
  read: (id: string, reportId: string, version: number, signal?: AbortSignal) => apiRequest<StudioSaved>(versionPath(id, reportId, version), { signal }),
  previewDataset: (id: string, definition: StudioDefinition, index: number, signal?: AbortSignal) => apiRequest<StudioDataset>(`${path(id)}/preview/widgets/${index}/dataset`, { method: 'POST', body: definition, signal }),
  savedDataset: (id: string, reportId: string, version: number, index: number, signal?: AbortSignal) => apiRequest<StudioDataset>(`${versionPath(id, reportId, version)}/widgets/${index}/dataset`, { signal }),
  liveDataset: (id: string, reportId: string, index: number, signal?: AbortSignal) => apiRequest<StudioDataset>(`${record(id, reportId)}/widgets/${index}/dataset`, { signal }),
  current: (id: string, reportId: string, signal?: AbortSignal) => apiRequest<StudioSaved>(record(id, reportId), { signal }),
  evidence: (id: string, saved: StudioSaved, widgetIndex: number, offset: number, limit: number, signal?: AbortSignal, group?: string, pivot?: string) => {
    const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    if (group !== undefined) query.set('group', group);
    if (pivot !== undefined) query.set('pivot', pivot);
    return apiRequest<StandardReportRow[]>(`${versionPath(id, saved.id, saved.version)}/widgets/${widgetIndex}/evidence?${query}`, { signal });
  },
  propose: (id: string, text: string, period: StudioPeriod) =>
    apiRequest<{ interpretation_version: string; definition: StudioDefinition; preview: StandardReport }>(`${path(id)}/proposals`, { method: 'POST', body: { text, period } }),
  preview: (id: string, definition: StudioDefinition, signal?: AbortSignal) => apiRequest<StandardReport>(`${path(id)}/preview`, { method: 'POST', body: definition, signal }),
  create: (id: string, requestKey: string, definition: StudioDefinition) => apiRequest<StudioSaved>(path(id), { method: 'POST', body: { request_key: requestKey, definition } }),
  revise: (id: string, saved: StudioSaved, definition: StudioDefinition) => apiRequest<StudioSaved>(record(id, saved.id), { method: 'PUT', body: { version: saved.version, definition } }),
  approve: (id: string, saved: StudioSaved) => apiRequest<StudioSaved>(`${versionPath(id, saved.id, saved.version)}/approve`, { method: 'POST', body: { digest: saved.digest } }),
  setDashboard: (id: string, saved: StudioSaved, mode: StudioDefinition['mode'], profiles: string[]) =>
    apiRequest<StudioSaved>(`${versionPath(id, saved.id, saved.version)}/dashboard`, {
      method: 'POST', body: { digest: saved.digest, mode, default_for_profiles: profiles },
    }),
  exportUrl: (id: string, saved: StudioSaved, format: 'xlsx' | 'pdf' | 'csv') => `${versionPath(id, saved.id, saved.version)}/export?format=${format}`,
};

export function studioPeriodQuery(period: StudioPeriod) {
  const query = new URLSearchParams();
  if (period.fiscal_year) query.set('fiscal_year', String(period.fiscal_year));
  else if (period.start_date && period.end_date) {
    query.set('start_date', period.start_date);
    query.set('end_date', period.end_date);
  } else return null;
  if (period.branch_id) query.set('branch_id', period.branch_id);
  return query.toString();
}
