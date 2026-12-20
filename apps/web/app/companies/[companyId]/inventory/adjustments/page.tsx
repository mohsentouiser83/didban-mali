import { InventoryAdjustmentsView } from '@/components/inventory/inventory-adjustments-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page(){
  return <RequirePermission module="inventory" action="view"><InventoryAdjustmentsView/></RequirePermission>;
}
