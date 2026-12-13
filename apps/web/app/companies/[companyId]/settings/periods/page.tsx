import type { Metadata } from 'next';

import { FiscalPeriodsView } from '@/components/ledger/fiscal-periods-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'دوره‌های مالی' };

export default function PeriodsPage() {
  return (
    <RequirePermission module="periods" action="view">
      <FiscalPeriodsView />
    </RequirePermission>
  );
}
