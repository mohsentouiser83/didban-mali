import { InventoryAdjustmentsView } from '@/components/inventory/inventory-adjustments-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default async function Page({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const query = await searchParams;
  return <RequirePermission module="inventory" action="view">
    <InventoryAdjustmentsView key={JSON.stringify(query)}/>
  </RequirePermission>;
}
