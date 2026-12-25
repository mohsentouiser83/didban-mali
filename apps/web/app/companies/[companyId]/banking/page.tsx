'use client';

import { redirect } from 'next/navigation';
import { RequirePermission } from '@/components/workspace/require-permission';
import { useCompany } from '@/components/workspace/company-access-provider';
import { bankingSections } from '@/lib/treasury-navigation';

export default function Page() {
  const { company, can } = useCompany();
  const first = bankingSections(can)[0];
  if (first) redirect(`/companies/${company.company_id}/treasury/${first.path}`);
  return <RequirePermission module="treasury" action="view">{null}</RequirePermission>;
}
