import { PurchaseListView } from '@/components/trade/purchase-list-view';
import { RequirePermission } from '@/components/workspace/require-permission';
import { readPurchaseStatus } from '@/lib/api/purchase-workflow';
import { readOrderListPage } from '@/lib/trade-orders';

export default async function Page({ searchParams }: { searchParams: Promise<{ page?: string | string[]; status?: string | string[] }> }) {
  const { page, status } = await searchParams;
  return <RequirePermission module="purchasing" action="view"><PurchaseListView page={readOrderListPage(page)} status={readPurchaseStatus(status)} /></RequirePermission>;
}
