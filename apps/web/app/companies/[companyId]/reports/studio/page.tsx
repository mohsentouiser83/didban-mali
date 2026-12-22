import { ReportStudioView } from '@/components/reports/report-studio-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default async function Page({ searchParams }: { searchParams: Promise<{ report?: string; version?: string; create?: string }> }) {
  const { report, version, create } = await searchParams;
  const parsed = Number(version);
  return <RequirePermission module="reports" action="view"><ReportStudioView key={`${report ?? ''}:${version ?? ''}:${create ?? ''}`} initialCreate={create === '1'} initialReportId={report} initialVersion={Number.isSafeInteger(parsed) && parsed > 0 ? parsed : undefined} /></RequirePermission>;
}
