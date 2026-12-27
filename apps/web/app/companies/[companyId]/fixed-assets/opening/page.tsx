import { FixedAssetsView } from '@/components/fixed-assets/assets-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="asset_register" action="view">
    <FixedAssetsView scope="opening" />
  </RequirePermission>;
}
