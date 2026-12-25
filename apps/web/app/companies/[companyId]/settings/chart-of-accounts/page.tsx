import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { ChartOfAccountsView } from '@/components/ledger/chart-of-accounts-view';
import { RequirePermission } from '@/components/workspace/require-permission';
import { accountRoleSettingsPath } from '@/lib/settings-catalog';

export const metadata: Metadata = { title: 'سرفصل حساب‌ها' };

export default async function ChartOfAccountsPage({ params, searchParams }: {
  params: Promise<{ companyId: string }>;
  searchParams: Promise<{ view?: string }>;
}) {
  if ((await searchParams).view === 'roles') {
    redirect(accountRoleSettingsPath((await params).companyId));
  }
  return (
    <RequirePermission module="chart_of_accounts" action="view">
      <ChartOfAccountsView />
    </RequirePermission>
  );
}
