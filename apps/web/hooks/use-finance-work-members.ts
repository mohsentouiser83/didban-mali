'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import type { Role } from '@/lib/api/types';
import { roleLabels } from '@/lib/access-labels';

export type WorkMember = { id: string; userId: string; name: string; role: Role | null; active: boolean };

export function useFinanceWorkMembers() {
  const { company, userId, can, access } = useCompany();
  const resource = useResource(can('members', 'view') ? `finance-work-members:${company.company_id}` : null,
    (signal) => accessApi.listMembers(company.company_id, { signal }));
  const members: WorkMember[] = (resource.data ?? []).map((member) => ({
    id: member.membership_id, userId: member.user_id, name: member.user_id === userId ? 'خودم' : member.display_name,
    role: member.role, active: member.is_active,
  }));
  if (access?.membership_id && !members.some((member) => member.id === access.membership_id)) {
    members.push({ id: access.membership_id, userId, name: 'خودم', role: access.role, active: true });
  }
  const options = members.filter((member) => member.active).map((member) => ({
    value: member.id, label: member.role ? `${member.name} · ${roleLabels[member.role]}` : member.name,
  }));
  return {
    ...resource, members, options,
    ownerName: (id: string) => members.find((member) => member.id === id)?.name ?? 'عضو شرکت',
    actorName: (id: string) => members.find((member) => member.userId === id)?.name ?? 'عضو شرکت',
    self: access?.membership_id ?? '',
  };
}
