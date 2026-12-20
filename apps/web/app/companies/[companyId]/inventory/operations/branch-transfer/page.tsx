import { InventoryRecordsView } from "@/components/inventory/inventory-records-view";
import { RequirePermission } from "@/components/workspace/require-permission";

export default function Page() {
  return <RequirePermission module="inventory" action="view"><InventoryRecordsView view="branch-transfer" /></RequirePermission>;
}
