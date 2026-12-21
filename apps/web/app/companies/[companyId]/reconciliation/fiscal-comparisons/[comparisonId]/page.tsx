import { FiscalComparisonDetails } from '@/components/tax/fiscal-comparisons-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params}:{params:Promise<{comparisonId:string}>}){const {comparisonId}=await params;return <RequirePermission module="tax" action="view"><FiscalComparisonDetails comparisonId={comparisonId}/></RequirePermission>;}
