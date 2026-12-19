import { StaffLoanEventView } from '@/components/payroll/staff-loan-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params}:{params:Promise<{employeeId:string;loanId:string;journalId:string}>}){const {employeeId,loanId,journalId}=await params;return <RequirePermission module="payroll" action="view"><StaffLoanEventView person={employeeId} loanId={loanId} journalId={journalId}/></RequirePermission>;}
