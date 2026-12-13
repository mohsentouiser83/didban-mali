import { apiRequest } from './client';

export const masterDataKind = {
  counterparty: { label: 'طرف حساب', plural: 'طرف‌های حساب', module: 'counterparties' },
  item: { label: 'کالا', plural: 'کالاها', module: 'items' },
  warehouse: { label: 'انبار', plural: 'انبارها', module: 'warehouses' },
  bank_account: { label: 'حساب بانکی', plural: 'حساب‌های بانکی', module: 'bank_accounts' },
  cash_box: { label: 'صندوق', plural: 'صندوق‌ها', module: 'cashboxes' },
  employee: { label: 'کارمند', plural: 'کارمندان', module: 'payroll' },
  project: { label: 'پروژه', plural: 'پروژه‌ها', module: 'dimensions' },
  cost_center: { label: 'مرکز هزینه', plural: 'مراکز هزینه', module: 'dimensions' },
  sales_channel: { label: 'کانال فروش', plural: 'کانال‌های فروش', module: 'dimensions' },
} as const;

export type MasterKind = keyof typeof masterDataKind;
export type MasterRecord = {
  id: string;
  kind: MasterKind;
  code: string;
  name: string;
  is_active: boolean;
  version: number;
  branch_id: string | null;
  currency_code: string | null;
  unit: string | null;
};

export type MasterInput = Pick<MasterRecord, 'code' | 'name' | 'branch_id' | 'currency_code' | 'unit'>;
export type Currency = {
  code: string;
  name: string;
  default_rate_source: string | null;
  version: number;
};

const root = (id: string) => `/api/companies/${encodeURIComponent(id)}/master-data`;

export const masterApi = {
  list(id: string, kind: MasterKind, signal?: AbortSignal, branchId?: string) {
    const filter = branchId ? `?branch_id=${encodeURIComponent(branchId)}` : '';
    return apiRequest<MasterRecord[]>(`${root(id)}/${kind}${filter}`, { signal });
  },
  create: (id: string, kind: MasterKind, body: MasterInput) =>
    apiRequest<MasterRecord>(`${root(id)}/${kind}`, { method: 'POST', body }),
  update: (id: string, record: MasterRecord, body: MasterInput) =>
    apiRequest<MasterRecord>(`${root(id)}/${record.kind}/${record.id}`, {
      method: 'PUT', body: { ...body, version: record.version },
    }),
  activate: (id: string, record: MasterRecord) =>
    apiRequest<MasterRecord>(`${root(id)}/${record.kind}/${record.id}/activation`, {
      method: 'PUT', body: { is_active: !record.is_active, version: record.version },
    }),
  currencies: (id: string, signal?: AbortSignal) =>
    apiRequest<Currency[]>(`${root(id)}/currencies`, { signal }),
  setCurrency: (id: string, code: string, body: Omit<Currency, 'code'>) =>
    apiRequest<Currency>(`${root(id)}/currencies/${encodeURIComponent(code)}`, { method: 'PUT', body }),
};
