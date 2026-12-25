import { SettlementWorkspace } from '@/components/trade/settlement-workspace';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="settlements" action="view">
    <RequirePermission module="counterparties" action="view">
      <SettlementWorkspace />
    </RequirePermission>
  </RequirePermission>;
}
