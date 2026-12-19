import { VatReconciliationView } from '@/components/tax/tax-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="tax" action="view"><RequirePermission module="reports" action="view"><RequirePermission module="reconciliation" action="view"><RequirePermission module="journals" action="view"><VatReconciliationView/></RequirePermission></RequirePermission></RequirePermission></RequirePermission>;}
