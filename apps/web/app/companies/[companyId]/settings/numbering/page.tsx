import type { Metadata } from 'next';

import { NumberSeriesView } from '@/components/company/number-series-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'شماره‌گذاری اسناد' };

export default function NumberSeriesPage() {
  return (
    <RequirePermission module="company_settings" action="view">
      <NumberSeriesView />
    </RequirePermission>
  );
}
