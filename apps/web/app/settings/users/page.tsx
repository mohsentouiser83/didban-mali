import type { Metadata } from 'next';
import { notFound, redirect } from 'next/navigation';

import { SystemStatusPanel } from '@/components/system/system-status-panel';
import { getSystemStatus } from '@/lib/system-status';

import { UsersView } from '@/components/access/users-view';
import { CompanySwitcher } from '@/components/workspace/company-switcher';
import { AppHeader } from '@/components/workspace/app-header';
import { getSessionState } from '@/lib/server-session';

export const metadata: Metadata = { title: 'مدیریت نصب' };
export const dynamic = 'force-dynamic';

export default async function UsersPage() {
  const state = await getSessionState();
  if (state.kind === 'signed_out') redirect(state.initialized ? '/login' : '/setup');
  if (state.kind === 'api_unreachable') redirect('/');
  if (!state.me.user.is_installation_admin) notFound();
  const status = await getSystemStatus();
  return (
    <>
      <AppHeader user={state.me.user} company={<CompanySwitcher companies={state.me.companies} canCreate allowManufacturing={process.env.DIDBAN_ENVIRONMENT !== 'production'} />} />
      <main className="mx-auto flex max-w-6xl motion-safe:animate-page-reveal flex-col gap-5 px-5 py-7 md:px-7">
        <UsersView />
        <SystemStatusPanel status={status} />
      </main>
    </>
  );
}
