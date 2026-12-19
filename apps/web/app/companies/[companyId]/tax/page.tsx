import { TaxView } from '@/components/tax/tax-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="tax" action="view"><TaxView/></RequirePermission>;}
