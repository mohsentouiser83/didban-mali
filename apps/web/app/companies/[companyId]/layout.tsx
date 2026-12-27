import { notFound, redirect } from 'next/navigation';
import { cookies } from 'next/headers';
import { startPageCookieName } from '@/lib/last-company';
import { dashboardHref } from '@/lib/workspace-navigation';
import type { ReactNode } from 'react';

import { AssistantChat } from '@/components/assistant/assistant-chat';
import { AppHeader } from '@/components/workspace/app-header';
import { CompanyAccessProvider } from '@/components/workspace/company-access-provider';
import { GlobalSearch } from '@/components/workspace/global-search';
import { SettingsMenu } from '@/components/workspace/settings-menu';
import { WorkspaceReportDate } from '@/components/workspace/workspace-report-date';
import { CompanyPeriodProvider, WorkspacePeriod } from '@/components/workspace/company-period-provider';
import { SettingsWorkspace } from '@/components/workspace/settings-workspace';
import { WorkspaceNavigation } from '@/components/workspace/workspace-navigation';
import { CompanySwitcher } from '@/components/workspace/company-switcher';
import { getSessionState, getWorkspace } from '@/lib/server-session';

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
  const [state, workspace] = await Promise.all([getSessionState(), getWorkspace(companyId)]);
  if (state.kind === 'signed_out') redirect(state.initialized ? '/login' : '/setup');
  if (state.kind === 'api_unreachable') redirect('/');
  const company = state.me.companies.find((item) => item.company_id === companyId);
  if (!company) notFound();
  const startPage = (await cookies()).get(startPageCookieName(state.me.user.user_id, companyId))?.value;

  return (
    <CompanyAccessProvider key={state.me.user.user_id + company.company_id} initialAccess={workspace?.access} company={company} userId={state.me.user.user_id}>
      <CompanyPeriodProvider initialPeriods={workspace?.periods ?? undefined}>
        <AssistantChat userName={state.me.user.display_name || state.me.user.email}
          startOnDashboard={startPage === 'dashboard'} navigation={<WorkspaceNavigation />} header={<AppHeader
          user={state.me.user}
          activeCompany={company}
          navigation={<WorkspaceNavigation mobile />}
          companyHref={dashboardHref(company.company_id)}
          company={<CompanySwitcher companies={state.me.companies} active={company}
            canCreate={state.me.user.is_installation_admin} allowManufacturing={process.env.DIDBAN_ENVIRONMENT !== 'production'} />}
          period={<><WorkspacePeriod /><WorkspaceReportDate /></>}
          actions={<><GlobalSearch /><SettingsMenu /></>}
        />}>
          <SettingsWorkspace>{children}</SettingsWorkspace>
        </AssistantChat>
      </CompanyPeriodProvider>
    </CompanyAccessProvider>
  );
}
