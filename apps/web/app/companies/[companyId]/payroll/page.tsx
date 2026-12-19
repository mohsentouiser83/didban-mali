import { PayrollView } from '@/components/payroll/payroll-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="payroll" action="view"><PayrollView/></RequirePermission>;}
