import { LedgerReportsView } from '@/components/ledger/ledger-reports-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="reports" action="view"><LedgerReportsView /></RequirePermission>;
}
