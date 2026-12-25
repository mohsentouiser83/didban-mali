import type { Metadata } from 'next';
import { notFound, redirect } from 'next/navigation';

import { SystemLogsView } from '@/components/access/system-logs-view';
import { AppHeader } from '@/components/workspace/app-header';
import { CompanySwitcher } from '@/components/workspace/company-switcher';
import { getSessionState } from '@/lib/server-session';

export const metadata: Metadata = { title: 'لاگ‌های سامانه' };
export const dynamic = 'force-dynamic';

export default async function SystemLogsPage() {
  const state = await getSessionState();
  if (state.kind === 'signed_out') redirect(state.initialized ? '/login' : '/setup');
  if (state.kind === 'api_unreachable') redirect('/');
  if (!state.me.user.is_installation_admin) notFound();

  return (
    <>
      <AppHeader user={state.me.user} company={<CompanySwitcher companies={state.me.companies} canCreate
        allowManufacturing={process.env.DIDBAN_ENVIRONMENT !== 'production'} />} />
      <main className="mx-auto flex max-w-7xl flex-col gap-5 px-5 py-7 md:px-7">
        <SystemLogsView />
      </main>
    </>
  );
}
