import { RemittanceView } from '@/components/payroll/remittance-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params}:{params:Promise<{listId:string;journalId:string}>}){const {journalId}=await params;return <RequirePermission module="payroll" action="view"><RemittanceView journalId={journalId}/></RequirePermission>;}
