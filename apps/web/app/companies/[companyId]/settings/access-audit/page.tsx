import type { Metadata } from 'next';

import { AccessAuditView } from '@/components/access/access-audit-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'سابقهٔ تغییر دسترسی' };

export default function AccessAuditPage() {
  return (
    <RequirePermission module="members" action="view">
      <AccessAuditView />
    </RequirePermission>
  );
}
