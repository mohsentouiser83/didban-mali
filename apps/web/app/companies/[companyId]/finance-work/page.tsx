import { FinanceWorkView } from '@/components/finance-work/finance-work-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="reports" action="view"><FinanceWorkView/></RequirePermission>;
}
