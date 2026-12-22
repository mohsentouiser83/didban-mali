import { TreasuryView } from '@/components/treasury/treasury-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="treasury" action="view"><TreasuryView /></RequirePermission>;
}
