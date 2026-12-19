import { notFound } from 'next/navigation';

import { ReportDeliveryView } from '@/components/reports/report-delivery-view';
import { RequirePermission } from '@/components/workspace/require-permission';
import { safeReportLink } from '@/lib/report-link';

export default async function Page({ params }: { params: Promise<{ companyId: string; reportId: string; version: string }> }) {
  const { companyId, reportId, version } = await params;
  if (!safeReportLink(`/report-links/${companyId}/${reportId}/versions/${version}`)) notFound();
  return <RequirePermission module="reports" action="export"><ReportDeliveryView reportId={reportId} version={Number(version)} /></RequirePermission>;
}
