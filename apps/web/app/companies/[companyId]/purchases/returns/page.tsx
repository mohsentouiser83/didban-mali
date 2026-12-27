import { InvoiceRegisterView } from "@/components/trade/invoice-register-view";
import { RequirePermission } from "@/components/workspace/require-permission";
export default function Page() { return <RequirePermission module="purchasing" action="view"><RequirePermission module="journals" action="view"><RequirePermission module="purchase_returns" action="view"><InvoiceRegisterView kind="purchase" mode="returns"/></RequirePermission></RequirePermission></RequirePermission>; }
