'use client';

import { redirect } from 'next/navigation';
import { RequirePermission } from '@/components/workspace/require-permission';
import { useCompany } from '@/components/workspace/company-access-provider';

export default function Page() {
  const { company: { company_id: id }, can } = useCompany();
  const base = `/companies/${id}/treasury`;
  if (can('settlements', 'view') && can('counterparties', 'view')) {
    if (can('sales', 'view')) redirect(`${base}/receipts`);
    if (can('purchasing', 'view')) redirect(`${base}/payments`);
  }
  if (can('treasury', 'view')) redirect(`${base}/transfers`);
  return <RequirePermission module="treasury" action="view">{null}</RequirePermission>;
}
