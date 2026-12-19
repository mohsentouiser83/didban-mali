import { apiRequest } from './client';
import type { DisplayUnit } from './company';

export type StandardReportRow = {
  label: string;
  opening_irr: string | null;
  change_irr: string | null;
  closing_irr: string | null;
  reference: string | null;
  document_date: string | null;
  interval_end_date: string | null;
  account_id: string | null;
  source_id: string | null;
  branch_id: string | null;
  status: string | null;
  journal_id: string | null;
  journal_version: number | null;
};

export type StandardReport = {
  kind: string;
  title: string;
  basis: {
    start_date: string;
    end_date: string;
    display_unit: DisplayUnit;
    settings_version: number;
    calculated_at: string;
  };
  policy_version: string;
  source_version: string;
  coverage: { code: string; description: string }[];
  columns: [string, string, string];
  sections: { label: string; rows: StandardReportRow[] }[];
  widget_sources?: { title: string; kind: string; source_version: string; columns: [string, string, string] }[];
};

const reportsPath = (companyId: string) => `/api/companies/${encodeURIComponent(companyId)}/standard-reports`;
const reportPath = (companyId: string, kind: string) => `${reportsPath(companyId)}/${encodeURIComponent(kind)}`;

export const standardReportsApi = {
  catalog: (companyId: string, signal?: AbortSignal) =>
    apiRequest<Record<string, string>>(reportsPath(companyId), { signal }),
  read: (companyId: string, kind: string, query: string, signal?: AbortSignal) =>
    apiRequest<StandardReport>(`${reportPath(companyId, kind)}?${query}`, { signal }),
  exportUrl: (companyId: string, kind: string, query: string, sourceVersion: string, format: 'xlsx' | 'pdf' | 'csv') => {
    const params = new URLSearchParams(query);
    params.set('source_version', sourceVersion);
    params.set('format', format);
    return `${reportPath(companyId, kind)}/export?${params}`;
  },
};
