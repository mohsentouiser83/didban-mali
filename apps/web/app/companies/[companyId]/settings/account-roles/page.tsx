import type { Metadata } from 'next';

import { AccountRolesView } from '@/components/ledger/account-roles-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'حساب‌های پیش‌فرض عملیات' };

export default function AccountRolesPage() {
  return (
    <RequirePermission module="chart_of_accounts" action="view">
      <AccountRolesView />
    </RequirePermission>
  );
}
