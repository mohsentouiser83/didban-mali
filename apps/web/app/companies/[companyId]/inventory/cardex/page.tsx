import { InventoryCardexView } from '@/components/inventory/inventory-cardex-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default async function Page({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const query = await searchParams;
  return <RequirePermission module="inventory" action="view">
    <InventoryCardexView key={JSON.stringify(query)}/>
  </RequirePermission>;
}
