import { AssetSalesView } from '@/components/fixed-assets/asset-sales-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="asset_register" action="view">
    <RequirePermission module="asset_retirement" action="view">
      <AssetSalesView />
    </RequirePermission>
  </RequirePermission>;
}
