import { HeartPulseIcon as HeartbeatIcon } from '@solar-icons/react/line-duotone/heart-pulse';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';

import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { EmptyState } from '@/components/ui/states';
import { CompanySwitcher } from '@/components/workspace/company-switcher';
import { Panel } from '@/components/ui/panel';
import { PageHeader } from '@/components/ui/page-header';
import { AppHeader } from '@/components/workspace/app-header';
import { lastCompanyCookieName } from '@/lib/last-company';
import { getSessionState } from '@/lib/server-session';

export const dynamic = 'force-dynamic';

export default async function HomePage() {
  const state = await getSessionState();
  if (state.kind === 'signed_out') redirect(state.initialized ? '/login' : '/setup');

  if (state.kind === 'api_unreachable') {
    return (
      <>
        <AppHeader />
        <main className="mx-auto flex max-w-6xl motion-safe:animate-page-reveal flex-col gap-5 px-5 py-7 md:px-7">
          <PageHeader
            icon={<HeartbeatIcon size={24} />}
            title="وضعیت سامانه"
          />
          <Panel><p role="alert">سامانه موقتاً در دسترس نیست. دوباره تلاش کنید.</p></Panel>
        </main>
      </>
    );
  }

  const { user, companies } = state.me;
  if (companies.length) {
    const rememberedId = (await cookies()).get(lastCompanyCookieName(user.user_id))?.value;
    const company = companies.find(item => item.company_id === rememberedId) ?? companies[0];
    redirect(`/companies/${company.company_id}`);
  }
  return (
    <>
      <AppHeader user={user} company={<CompanySwitcher companies={companies} canCreate={user.is_installation_admin} allowManufacturing={process.env.DIDBAN_ENVIRONMENT !== 'production'} />} />
      <main className="mx-auto flex max-w-6xl motion-safe:animate-page-reveal flex-col gap-5 px-5 py-7 md:px-7">
        <Panel>
          <EmptyState icon={<BuildingsIcon size={40} />} title="هنوز شرکتی ندارید"
            description={user.is_installation_admin ? 'از منوی شرکت‌ها، نخستین شرکت را بسازید.' : 'مدیر نصب یا مالک شرکت باید شما را به شرکت اضافه کند.'} />
        </Panel>
      </main>
    </>
  );
}
