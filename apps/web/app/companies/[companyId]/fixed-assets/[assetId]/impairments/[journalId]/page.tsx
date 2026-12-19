import { ImpairmentDetailsView } from '@/components/fixed-assets/asset-details-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params}:{params:Promise<{assetId:string;journalId:string}>}){const {assetId,journalId}=await params;return <RequirePermission module="fixed_assets" action="view"><ImpairmentDetailsView assetId={assetId} journalId={journalId}/></RequirePermission>;}
