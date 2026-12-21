import { ServiceInvoiceEditor } from '@/components/trade/service-invoice-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="purchasing" action="create"><RequirePermission module="journals" action="create"><RequirePermission module="chart_of_accounts" action="view"><ServiceInvoiceEditor/></RequirePermission></RequirePermission></RequirePermission>;}
