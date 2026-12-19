import { VatRulesView } from '@/components/tax/vat-rules-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="tax" action="view"><VatRulesView/></RequirePermission>;}
