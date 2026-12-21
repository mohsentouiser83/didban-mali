import {DirectInvoiceEditor} from '@/components/trade/direct-invoice-editor';
import {RequirePermission} from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="sales" action="create"><DirectInvoiceEditor kind="sale"/></RequirePermission>;}
