import { StaffLoanView } from '@/components/payroll/staff-loan-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params}:{params:Promise<{employeeId:string;loanId:string}>}){const {employeeId,loanId}=await params;return <RequirePermission module="payroll" action="view"><StaffLoanView person={employeeId} loanId={loanId}/></RequirePermission>;}
