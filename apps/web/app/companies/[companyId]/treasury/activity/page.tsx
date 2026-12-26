import { TreasuryActivityView } from '@/components/treasury/treasury-activity-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() {
  return <RequirePermission module="cash_activity" action="view"><RequirePermission module="reports" action="view"><TreasuryActivityView /></RequirePermission></RequirePermission>;
}
