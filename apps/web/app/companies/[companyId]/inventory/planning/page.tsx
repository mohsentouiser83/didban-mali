import { InventoryView } from "@/components/inventory/inventory-view";
import { RequirePermission } from "@/components/workspace/require-permission";

export default function Page() {
  return <RequirePermission module="inventory" action="view"><InventoryView initialView="planning" /></RequirePermission>;
}
