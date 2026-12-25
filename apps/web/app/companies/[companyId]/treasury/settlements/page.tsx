import { SettlementWorkspace } from '@/components/trade/settlement-workspace';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="settlements" alternativeModule="treasury" action="view">
    <SettlementWorkspace />
  </RequirePermission>;
}
