import { notFound, redirect } from 'next/navigation';
import type { ReactNode } from 'react';

import { Badge } from '@/components/ui/badge';
import { AppHeader } from '@/components/workspace/app-header';
import { CompanyAccessProvider } from '@/components/workspace/company-access-provider';
import { SettingsMenu } from '@/components/workspace/settings-menu';
import { profileLabels } from '@/lib/access-labels';
import { getSessionState } from '@/lib/server-session';

export const dynamic = 'force-dynamic';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// Company workspace. Membership is resolved on the server before rendering;
// a company the caller cannot access is reported as not found.
export default async function CompanyLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ companyId: string }>;
}) {
  const { companyId } = await params;
  if (!UUID.test(companyId)) notFound();
  const state = await getSessionState();
  if (state.kind === 'signed_out') redirect(state.initialized ? '/login' : '/setup');
  if (state.kind === 'api_unreachable') redirect('/');
  const company = state.me.companies.find((item) => item.company_id === companyId);
  if (!company) notFound();

  return (
    <CompanyAccessProvider key={company.company_id} company={company} userId={state.me.user.user_id}>
      <AppHeader
        user={state.me.user}
        company={
          <div className="flex min-w-0 items-center gap-2 border-s border-border ps-3">
            <span className="sr-only">شرکت فعال:</span>
            <span className="truncate text-sm font-medium">{company.name}</span>
            <Badge>{profileLabels[company.profile]}</Badge>
          </div>
        }
        actions={<SettingsMenu />}
      />
      <main className="mx-auto flex max-w-6xl animate-page-reveal flex-col gap-5 px-5 py-7 md:px-7">{children}</main>
    </CompanyAccessProvider>
  );
}
