import { InvoiceRegisterView } from "@/components/trade/invoice-register-view";
import { RequirePermission } from "@/components/workspace/require-permission";
export default function Page() { return <RequirePermission module="sales" action="view"><RequirePermission module="inventory" action="view"><RequirePermission module="journals" action="view"><InvoiceRegisterView kind="sale" returns/></RequirePermission></RequirePermission></RequirePermission>; }
