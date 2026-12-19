import { FixedAssetsView } from '@/components/fixed-assets/assets-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="fixed_assets" action="view"><FixedAssetsView/></RequirePermission>;}
