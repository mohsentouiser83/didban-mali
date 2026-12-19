// Wire types for the access API. They mirror the server schemas exactly.

export type Role = 'finance_manager' | 'advisor' | 'owner' | 'viewer';
export type CompanyProfile = 'commercial' | 'manufacturing';
export type BranchScope = 'all' | 'selected';
export type OverrideEffect = 'allow' | 'deny';

export type User = {
  user_id: string;
  email: string;
  display_name: string;
  is_installation_admin: boolean;
};

export type Company = {
  company_id: string;
  name: string;
  profile: CompanyProfile;
  role: Role | null;
};

export type Me = { user: User; companies: Company[] };

export type Permission = { module: string; action: string };

export type CompanyAccess = {
  company_id: string;
  membership_id: string | null;
  role: Role | null;
  branch_scope: BranchScope;
  branch_ids: string[];
  is_installation_admin: boolean;
  permissions: Permission[];
};

export type Catalog = {
  roles: Role[];
  modules: { module: string; actions: string[] }[];
};

export type Branch = {
  id: string;
  code: string;
  name: string;
  is_active: boolean;
  version: number;
};

export type Member = {
  membership_id: string;
  user_id: string;
  email: string;
  display_name: string;
  role: Role;
  branch_scope: BranchScope;
  is_active: boolean;
  version: number;
};

export type PermissionEntry = {
  module: string;
  action: string;
  role_default: boolean;
  override: OverrideEffect | null;
  effective: boolean;
};

export type MemberDetail = {
  member: Member;
  branch_ids: string[];
  permissions: PermissionEntry[];
};

export type AuditEvent = {
  event_id: string;
  event: string;
  actor_email: string | null;
  subject_email: string | null;
  detail: Record<string, unknown>;
  created_at: string;
};
