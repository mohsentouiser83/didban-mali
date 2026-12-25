import type { Metadata } from 'next';
import { UnitsView } from '@/components/ledger/units-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'واحدها' };

export default function UnitsPage() {
  return (
    <RequirePermission module="items" action="view">
      <UnitsView />
    </RequirePermission>
  );
}
