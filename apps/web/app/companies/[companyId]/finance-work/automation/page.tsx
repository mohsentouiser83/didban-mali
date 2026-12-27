import { FinanceAutomationView } from '@/components/finance-work/finance-automation-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="finance_automation" action="view"><FinanceAutomationView/></RequirePermission>;
}
