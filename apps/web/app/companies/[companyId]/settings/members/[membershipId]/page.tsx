import type { Metadata } from 'next';
import { notFound } from 'next/navigation';

import { MemberDetailView } from '@/components/access/member-detail-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'جزئیات عضو' };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function MemberPage({ params }: { params: Promise<{ membershipId: string }> }) {
  const { membershipId } = await params;
  if (!UUID.test(membershipId)) notFound();
  return (
    <RequirePermission module="members" action="view">
      <MemberDetailView membershipId={membershipId} />
    </RequirePermission>
  );
}
