import { InventoryDocumentsView } from '@/components/inventory/inventory-documents-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="inventory" action="view"><InventoryDocumentsView direction="out" /></RequirePermission>;
}
