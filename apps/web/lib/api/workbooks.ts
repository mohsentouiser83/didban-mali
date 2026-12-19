import { apiRequest } from './client';

export type WorkbookKind = 'opening-balances' | 'chart' | 'counterparties' | 'items'
  | 'warehouses' | 'bank-accounts' | 'cashboxes' | 'dimensions' | 'manual-journals' | 'employees'
  | 'opening-inventory' | 'opening-assets' | 'opening-checks' | 'opening-invoices' | 'opening-foreign-invoices'
  | 'purchase-orders' | 'sales-orders' | 'bank-statements' | 'purchase-budgets' | 'fiscal-invoice-observations'
  | 'replenishment-policies' | 'settlement-drafts' | 'employment-agreements' | 'payroll-attendance';
export type WorkbookMode = 'standard' | 'external';
export type WorkbookMapping = { sheet: string; header_row: number; columns: Record<string, number> };

export type WorkbookImport = {
  id: string;
  version: number;
  status: 'processing' | 'needs_mapping' | 'ready' | 'failed' | 'confirmed';
  filename: string;
  error: string | null;
  mapping_warning: string | null;
  mapping: WorkbookMapping | null;
  fields: { key: string; label: string; required: boolean }[];
  sheets: { name: string; header_rows: string[][] }[];
  rows: {
    row: number;
    values: Record<string, string | null>;
    errors: { field: string | null; code: string }[];
    duplicate: boolean;
  }[];
  effects: { resource: string; id: string; version: number }[];
};

const base = (companyId: string, kind: WorkbookKind) => `/api/companies/${encodeURIComponent(companyId)}/imports/${kind}`;
const entry = (companyId: string, kind: WorkbookKind, id: string) => `${base(companyId, kind)}/${encodeURIComponent(id)}`;

export const workbooksApi = {
  template: (companyId: string, kind: WorkbookKind) => `${base(companyId, kind)}/template`,
  preview: (companyId: string, kind: WorkbookKind, id: string) => `${entry(companyId, kind, id)}/preview`,
  source: (companyId: string, kind: WorkbookKind, id: string) => `${entry(companyId, kind, id)}/source`,
  upload(companyId: string, kind: WorkbookKind, mode: WorkbookMode, file: File) {
    const query = new URLSearchParams({ mode });
    return apiRequest<WorkbookImport>(`${base(companyId, kind)}?${query}`, {
      method: 'POST',
      headers: { 'X-Didban-Source-Name': encodeURIComponent(file.name) },
      body: file.slice(0, file.size, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    });
  },
  get: (companyId: string, kind: WorkbookKind, id: string, signal?: AbortSignal) =>
    apiRequest<WorkbookImport>(entry(companyId, kind, id), { signal }),
  map(companyId: string, kind: WorkbookKind, id: string, version: number, mapping: WorkbookMapping) {
    return apiRequest<WorkbookImport>(`${entry(companyId, kind, id)}/mapping`, {
      method: 'PUT', body: { ...mapping, version },
    });
  },
  confirm(companyId: string, kind: WorkbookKind, id: string, version: number) {
    return apiRequest<WorkbookImport>(`${entry(companyId, kind, id)}/confirm`, {
      method: 'POST', body: { version },
    });
  },
};
