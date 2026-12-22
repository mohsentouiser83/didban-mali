import { ReportCatalog } from '@/components/reports/report-catalog';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="reports" action="view"><ReportCatalog /></RequirePermission>;
}
