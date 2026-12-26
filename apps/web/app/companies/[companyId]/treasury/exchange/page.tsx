import { ExchangeView } from '@/components/treasury/exchange-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() {
  return <RequirePermission module="treasury" alternativeModule="exchange_rates" action="view"><ExchangeView /></RequirePermission>;
}
