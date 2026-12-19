import { EmployeeView } from '@/components/payroll/employee-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params}:{params:Promise<{employeeId:string}>}){const {employeeId}=await params;return <RequirePermission module="payroll" action="view"><EmployeeView employeeId={employeeId}/></RequirePermission>;}
