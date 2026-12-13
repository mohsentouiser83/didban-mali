import type { Metadata } from 'next';
import { notFound, redirect } from 'next/navigation';

import { UsersView } from '@/components/access/users-view';
import { AppHeader } from '@/components/workspace/app-header';
import { getSessionState } from '@/lib/server-session';

export const metadata: Metadata = { title: 'کاربران نصب' };
export const dynamic = 'force-dynamic';

export default async function UsersPage() {
  const state = await getSessionState();
  if (state.kind === 'signed_out') redirect(state.initialized ? '/login' : '/setup');
  if (state.kind === 'api_unreachable') redirect('/');
  if (!state.me.user.is_installation_admin) notFound();
  return (
    <>
      <AppHeader user={state.me.user} />
      <main className="mx-auto flex max-w-6xl animate-page-reveal flex-col gap-5 px-5 py-7 md:px-7">
        <UsersView />
      </main>
    </>
  );
}
