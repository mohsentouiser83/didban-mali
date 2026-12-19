import { BudgetView } from '@/components/budgets/budget-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="budgets" action="view"><BudgetView/></RequirePermission>;}
