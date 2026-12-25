'use client';

import { redirect } from 'next/navigation';
import { RequirePermission } from '@/components/workspace/require-permission';
import { useCompany } from '@/components/workspace/company-access-provider';
import { bankingSections, settlementLists } from '@/lib/treasury-navigation';

export default function Page() {
  const { company: { company_id: id }, can } = useCompany();
  const base = `/companies/${id}/treasury`;
  const first = settlementLists(can)[0] ?? bankingSections(can)[0];
  if (first) redirect(`${base}/${first.path}`);
  return <RequirePermission module="treasury" action="view">{null}</RequirePermission>;
}
