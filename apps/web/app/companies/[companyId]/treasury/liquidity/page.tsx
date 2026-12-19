import { LiquidityView } from '@/components/treasury/liquidity-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() {
  return <RequirePermission module="treasury" action="view"><LiquidityView /></RequirePermission>;
}
