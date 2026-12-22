import { OrderRecordView } from '@/components/trade/order-record-view';
import { RequirePermission } from '@/components/workspace/require-permission';
import { readOrderListPage } from '@/lib/trade-orders';

export default async function Page({ params, searchParams }: {
  params: Promise<{ orderId: string }>;
  searchParams: Promise<{ page?: string | string[] }>;
}) {
  const [{ orderId }, { page }] = await Promise.all([params, searchParams]);
  return (
    <RequirePermission module="purchasing" action="view">
      <OrderRecordView kind="purchase" orderId={orderId} listPage={readOrderListPage(page)} />
    </RequirePermission>
  );
}
