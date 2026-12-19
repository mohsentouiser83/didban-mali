import { notFound, redirect } from 'next/navigation';

import { safeReportLink } from '@/lib/report-link';
import { getSessionState } from '@/lib/server-session';

export const dynamic = 'force-dynamic';

export default async function ReportLinkPage({ params }: { params: Promise<{ companyId: string; reportId: string; version: string }> }) {
  const { companyId, reportId, version } = await params;
  const landing = safeReportLink(`/report-links/${companyId}/${reportId}/versions/${version}`);
  if (!landing) notFound();
  const state = await getSessionState();
  if (state.kind === 'signed_out') redirect(`/login?${new URLSearchParams({ next: landing })}`);
  if (state.kind === 'api_unreachable') redirect('/');
  if (!state.me.companies.some((company) => company.company_id === companyId)) notFound();
  redirect(`/companies/${companyId}/reports/studio?${new URLSearchParams({ report: reportId, version })}`);
}
