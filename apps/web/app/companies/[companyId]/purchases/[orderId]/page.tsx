import { OrderRecordView } from '@/components/trade/order-record-view';
import { RequirePermission } from '@/components/workspace/require-permission';
import { readPurchaseStatus } from '@/lib/api/purchase-workflow';
import { readOrderListPage } from '@/lib/trade-orders';

export default async function Page({ params, searchParams }: {
  params: Promise<{ orderId: string }>;
  searchParams: Promise<{ page?: string | string[]; status?: string | string[] }>;
}) {
  const [{ orderId }, { page, status }] = await Promise.all([params, searchParams]);
  return (
    <RequirePermission module="purchasing" action="view">
      <OrderRecordView kind="purchase" orderId={orderId} listPage={readOrderListPage(page)} purchaseStatus={readPurchaseStatus(status)} />
    </RequirePermission>
  );
}
