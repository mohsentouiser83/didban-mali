import type { Metadata } from 'next';

import { AccessProfilesView } from '@/components/access/access-profiles-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'تعریف دسترسی‌ها' };

export default function AccessProfilesPage() {
  return (
    <RequirePermission module="members" action="view">
      <AccessProfilesView />
    </RequirePermission>
  );
}
