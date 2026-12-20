import type { Metadata } from 'next';

import { MembersView } from '@/components/access/members-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'اعضا و دسترسی‌ها' };

export default function MembersPage() {
  return (
    <RequirePermission module="members" action="view">
      <MembersView />
    </RequirePermission>
  );
}
