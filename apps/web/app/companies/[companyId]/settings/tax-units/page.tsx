import type { Metadata } from 'next';

import { BranchUnitsView } from '@/components/company/branch-units-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'واحدهای مالیاتی و بیمه' };

export default function TaxUnitsPage() {
  return (
    <RequirePermission module="tax_units" action="view">
      <BranchUnitsView />
    </RequirePermission>
  );
}
