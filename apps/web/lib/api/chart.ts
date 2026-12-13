// Chart of accounts API calls (D25). The server rechecks membership,
// chart_of_accounts permission, and the current version on every call.

import { apiRequest } from './client';

export type AccountLevel = 'group' | 'general' | 'subsidiary';
export type NormalBalance = 'debit' | 'credit' | 'either';
export type DetailType = 'counterparty' | 'bank_account' | 'cash_box' | 'employee';

export type ChartOrigin = { template_code: string; template_version: number; created_at: string };

export type DetailPosition = { type: DetailType; required: boolean };

export type ChartAccount = {
  id: string;
  level: AccountLevel;
  code: string;
  parent_id: string | null;
  title: string;
  normal_balance: NormalBalance | null;
  detail1: DetailPosition | null;
  detail2: DetailPosition | null;
  is_active: boolean;
  has_postings: boolean;
  version: number;
};

export type AccountRole = { role: string; account_id: string; version: number; updated_at: string };
export type AccountInput = Pick<ChartAccount, 'level' | 'code' | 'parent_id' | 'title' | 'normal_balance' | 'detail1' | 'detail2'>;

type Opts = { signal?: AbortSignal };
const chart = (companyId: string) => `/api/companies/${encodeURIComponent(companyId)}/chart-of-accounts`;

export const chartApi = {
  origin: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<{ chart: ChartOrigin | null }>(chart(companyId), { signal }),
  create: (companyId: string, templateCode: 'commercial') =>
    apiRequest<ChartOrigin>(chart(companyId), { method: 'POST', body: { template_code: templateCode } }),
  accounts: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<ChartAccount[]>(`${chart(companyId)}/accounts`, { signal }),
  createAccount: (companyId: string, body: AccountInput) =>
    apiRequest<ChartAccount>(`${chart(companyId)}/accounts`, { method: 'POST', body }),
  updateAccount: (companyId: string, account: ChartAccount, body: AccountInput) =>
    apiRequest<ChartAccount>(`${chart(companyId)}/accounts/${account.id}`, {
      method: 'PUT', body: { ...body, version: account.version },
    }),
  activateAccount: (companyId: string, account: ChartAccount) =>
    apiRequest<ChartAccount>(`${chart(companyId)}/accounts/${account.id}/activation`, {
      method: 'PUT', body: { is_active: !account.is_active, version: account.version },
    }),
  roles: (companyId: string, { signal }: Opts = {}) => apiRequest<AccountRole[]>(`${chart(companyId)}/roles`, { signal }),
  operatingRoles: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<string[]>(`${chart(companyId)}/role-catalog`, { signal }),
  setRole: (companyId: string, role: string, body: { account_id: string; version: number }) =>
    apiRequest<AccountRole>(`${chart(companyId)}/roles/${encodeURIComponent(role)}`, { method: 'PUT', body }),
};
