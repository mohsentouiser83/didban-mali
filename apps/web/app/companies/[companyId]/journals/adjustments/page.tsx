import { PeriodAdjustmentsView } from '@/components/ledger/period-adjustments-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="journals" action="view"><PeriodAdjustmentsView/></RequirePermission>;}
