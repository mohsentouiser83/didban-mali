import { LiquidityForecastView } from '@/components/treasury/liquidity-forecast-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() {
  return <RequirePermission module="treasury" action="view"><LiquidityForecastView /></RequirePermission>;
}
