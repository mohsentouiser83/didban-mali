import { LedgerReportsView } from '@/components/ledger/ledger-reports-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default async function Page({params}: {params: Promise<{reportKind: string}>}) {
  const {reportKind} = await params;
  return <RequirePermission module="reports" action="view"><LedgerReportsView key={reportKind} report={reportKind}/></RequirePermission>;
}
