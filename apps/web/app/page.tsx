import { HeartbeatIcon } from '@phosphor-icons/react/dist/ssr';
import { redirect } from 'next/navigation';

import { CompaniesView } from '@/components/companies/companies-view';
import { SystemStatusPanel } from '@/components/system/system-status-panel';
import { PageHeader } from '@/components/ui/page-header';
import { AppHeader } from '@/components/workspace/app-header';
import { getSessionState } from '@/lib/server-session';
import { getSystemStatus } from '@/lib/system-status';

export const dynamic = 'force-dynamic';

export default async function HomePage() {
  const state = await getSessionState();
  if (state.kind === 'signed_out') redirect(state.initialized ? '/login' : '/setup');

  if (state.kind === 'api_unreachable') {
    const status = await getSystemStatus();
    return (
      <>
        <AppHeader />
        <main className="mx-auto flex max-w-6xl animate-page-reveal flex-col gap-5 px-5 py-7 md:px-7">
          <PageHeader
            icon={<HeartbeatIcon size={24} weight="duotone" />}
            title="وضعیت سامانه"
            description="آمادگی سرویسهای نصب این سازمان"
          />
          <SystemStatusPanel status={status} />
        </main>
      </>
    );
  }

  const { user, companies } = state.me;
  const status = user.is_installation_admin ? await getSystemStatus() : null;
  return (
    <>
      <AppHeader user={user} />
      <main className="mx-auto flex max-w-6xl animate-page-reveal flex-col gap-5 px-5 py-7 md:px-7">
        <CompaniesView companies={companies} canCreate={user.is_installation_admin} />
        {status ? <SystemStatusPanel status={status} /> : null}
      </main>
    </>
  );
}
