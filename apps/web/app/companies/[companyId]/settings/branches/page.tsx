import type { Metadata } from 'next';

import { BranchesView } from '@/components/access/branches-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'شعبهها' };

export default function BranchesPage() {
  return (
    <RequirePermission module="branches" action="view">
      <BranchesView />
    </RequirePermission>
  );
}
