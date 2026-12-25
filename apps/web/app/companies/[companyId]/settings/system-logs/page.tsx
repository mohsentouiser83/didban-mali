import type { Metadata } from 'next';
import { notFound } from 'next/navigation';

import { SystemLogsView } from '@/components/access/system-logs-view';
import { getSessionState } from '@/lib/server-session';

export const metadata: Metadata = { title: 'لاگ‌های سامانه' };

export default async function SystemLogsPage() {
  const state = await getSessionState();
  if (state.kind !== 'signed_in' || !state.me.user.is_installation_admin) notFound();

  return <SystemLogsView />;
}
