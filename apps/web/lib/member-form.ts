// Shared rules for the member forms. The server enforces the same rules.

import { roleLabels } from './access-labels';
import type { CompanyAccess, Role } from './api/types';

const PRIVILEGED: ReadonlySet<Role> = new Set<Role>(['owner', 'finance_manager']);

// Roles the caller may assign: privileged roles need the owner or an installation admin.
export function assignableRoles(access: CompanyAccess | undefined): { value: Role; label: string }[] {
  const privileged = Boolean(access && (access.is_installation_admin || access.role === 'owner'));
  return (Object.keys(roleLabels) as Role[])
    .filter((role) => privileged || !PRIVILEGED.has(role))
    .map((role) => ({ value: role, label: roleLabels[role] }));
}
