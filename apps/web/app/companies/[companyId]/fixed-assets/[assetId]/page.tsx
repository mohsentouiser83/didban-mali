import { AssetDetailsView } from '@/components/fixed-assets/asset-details-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params}:{params:Promise<{assetId:string}>}){const {assetId}=await params;return <RequirePermission module="fixed_assets" action="view"><AssetDetailsView assetId={assetId}/></RequirePermission>;}
