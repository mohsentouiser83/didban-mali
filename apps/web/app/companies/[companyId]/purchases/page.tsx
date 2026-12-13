import { OrderListView } from '@/components/trade/order-list-view';
import { RequirePermission } from '@/components/workspace/require-permission';
import { readOrderListPage } from '@/lib/trade-orders';

export default async function Page({ searchParams }: { searchParams: Promise<{ page?: string | string[] }> }) {
  const { page } = await searchParams;
  return <RequirePermission module="purchasing" action="view"><OrderListView kind="purchase" page={readOrderListPage(page)} /></RequirePermission>;
}
