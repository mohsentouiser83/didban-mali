import { BankReconciliationView } from '@/components/reconciliation/bank-reconciliation-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="reconciliation" action="view"><BankReconciliationView /></RequirePermission>;
}
