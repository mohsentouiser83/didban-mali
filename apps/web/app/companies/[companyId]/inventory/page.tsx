import { InventoryView } from '@/components/inventory/inventory-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({searchParams}: {searchParams: Promise<Record<string,string|string[]|undefined>>}) {
  const query=await searchParams;
  return <RequirePermission module="inventory" action="view"><InventoryView key={JSON.stringify(query)}/></RequirePermission>;
}
