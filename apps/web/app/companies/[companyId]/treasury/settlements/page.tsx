import { SettlementWorkspace } from '@/components/trade/settlement-workspace';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="settlements" alternativeModule="treasury_transfers" action="view">
    <SettlementWorkspace />
  </RequirePermission>;
}
