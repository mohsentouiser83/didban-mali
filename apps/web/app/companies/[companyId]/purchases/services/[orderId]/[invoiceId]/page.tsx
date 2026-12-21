import { ServiceInvoiceDetail } from '@/components/trade/service-invoice-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params}:{params:Promise<{orderId:string;invoiceId:string}>}){const {orderId,invoiceId}=await params;return <RequirePermission module="purchasing" action="view"><ServiceInvoiceDetail orderId={orderId} invoiceId={invoiceId}/></RequirePermission>;}
