// Access API calls. Every company call is rechecked on the server against the
// caller's current membership and permissions.

import { apiRequest } from './client';
import type {
  AccessProfile,
  AuditEvent,
  Branch,
  BranchScope,
  Catalog,
  Company,
  CompanyAccess,
  CompanyProfile,
  Me,
  Member,
  MemberDetail,
  User,
} from './types';

type Opts = { signal?: AbortSignal };
const company = (companyId: string) => `/api/companies/${encodeURIComponent(companyId)}`;

export const accessApi = {
  setup: (body: { organization_name: string; email: string; display_name: string; passphrase: string }) =>
    apiRequest<User>('/api/setup', { method: 'POST', body }),
  login: (body: { email: string; passphrase: string }) => apiRequest<User>('/api/auth/login', { method: 'POST', body }),
  logout: () => apiRequest<void>('/api/auth/logout', { method: 'POST' }),
  me: ({ signal }: Opts = {}) => apiRequest<Me>('/api/auth/me', { signal }),

  listUsers: ({ signal }: Opts = {}) => apiRequest<User[]>('/api/users', { signal }),
  createUser: (body: { email: string; display_name: string; passphrase: string; is_installation_admin: boolean }) =>
    apiRequest<User>('/api/users', { method: 'POST', body }),
  listCompanies: ({ signal }: Opts = {}) => apiRequest<Company[]>('/api/companies', { signal }),
  createCompany: (body: { name: string; profile: CompanyProfile }) =>
    apiRequest<Company>('/api/companies', { method: 'POST', body }),
  catalog: ({ signal }: Opts = {}) => apiRequest<Catalog>('/api/permissions/catalog', { signal }),

  myAccess: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<CompanyAccess>(`${company(companyId)}/access`, { signal }),

  listBranches: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<Branch[]>(`${company(companyId)}/branches`, { signal }),
  createBranch: (companyId: string, body: { code: string; name: string }) =>
    apiRequest<Branch>(`${company(companyId)}/branches`, { method: 'POST', body }),
  updateBranch: (companyId: string, branchId: string, body: { version: number; name?: string; is_active?: boolean }) =>
    apiRequest<Branch>(`${company(companyId)}/branches/${encodeURIComponent(branchId)}`, { method: 'PATCH', body }),

  listMembers: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<Member[]>(`${company(companyId)}/members`, { signal }),
  addMember: (companyId: string, body: { email: string; branch_scope: BranchScope; branch_ids: string[]; profile_ids?: string[]; new_user?: { display_name: string; passphrase: string } }) =>
    apiRequest<MemberDetail>(`${company(companyId)}/members`, { method: 'POST', body }),
  getMember: (companyId: string, membershipId: string, { signal }: Opts = {}) =>
    apiRequest<MemberDetail>(`${company(companyId)}/members/${encodeURIComponent(membershipId)}`, { signal }),
  updateMember: (
    companyId: string,
    membershipId: string,
    body: { version: number; branch_scope?: BranchScope; branch_ids?: string[]; is_active?: boolean },
  ) =>
    apiRequest<MemberDetail>(`${company(companyId)}/members/${encodeURIComponent(membershipId)}`, {
      method: 'PATCH',
      body,
    }),
  listAccessProfiles: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<AccessProfile[]>(`${company(companyId)}/access-profiles`, { signal }),
  createAccessProfile: (companyId: string, body: { name: string; permissions: [string, string][] }) =>
    apiRequest<AccessProfile>(`${company(companyId)}/access-profiles`, { method: 'POST', body }),
  updateAccessProfile: (companyId: string, profileId: string, body: { version: number; name: string; permissions: [string, string][] }) =>
    apiRequest<AccessProfile>(`${company(companyId)}/access-profiles/${encodeURIComponent(profileId)}`, { method: 'PUT', body }),
  assignAccessProfiles: (companyId: string, membershipId: string, body: { version: number; profile_ids: string[] }) =>
    apiRequest<MemberDetail>(`${company(companyId)}/members/${encodeURIComponent(membershipId)}/access-profiles`, { method: 'PUT', body }),

  accessAudit: (companyId: string, { signal, limit = 200 }: Opts & { limit?: number } = {}) =>
    apiRequest<AuditEvent[]>(`${company(companyId)}/access-audit?limit=${limit}`, { signal }),
};
