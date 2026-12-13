import type { Metadata } from 'next';

import { ChartOfAccountsView } from '@/components/ledger/chart-of-accounts-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'سرفصل حسابها' };

export default function ChartOfAccountsPage() {
  return (
    <RequirePermission module="chart_of_accounts" action="view">
      <ChartOfAccountsView />
    </RequirePermission>
  );
}
