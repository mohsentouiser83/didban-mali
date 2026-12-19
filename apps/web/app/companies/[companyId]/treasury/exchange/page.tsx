import { ExchangeView } from '@/components/treasury/exchange-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() {
  return <RequirePermission module="treasury" action="view"><ExchangeView /></RequirePermission>;
}
