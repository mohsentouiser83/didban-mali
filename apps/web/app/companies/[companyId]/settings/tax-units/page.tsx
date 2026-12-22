import type { Metadata } from 'next';

import { TaxUnitsView } from '@/components/company/tax-units-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'واحد‌های مالیاتی شعبه' };

export default function TaxUnitsPage() {
  return (
    <RequirePermission module="company_settings" action="view">
      <TaxUnitsView />
    </RequirePermission>
  );
}
