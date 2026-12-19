import { DeductionRecordView } from '@/components/payroll/deduction-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params}:{params:Promise<{listId:string}>}){const {listId}=await params;return <RequirePermission module="payroll" action="view"><DeductionRecordView listId={listId}/></RequirePermission>;}
