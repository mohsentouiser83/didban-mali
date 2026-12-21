import { FiscalComparisonsView } from '@/components/tax/fiscal-comparisons-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="tax" action="view"><FiscalComparisonsView/></RequirePermission>;}
