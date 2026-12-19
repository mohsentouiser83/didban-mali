import { SalesQuotesView } from '@/components/trade/sales-quotes-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="sales" action="view"><SalesQuotesView /></RequirePermission>;
}
