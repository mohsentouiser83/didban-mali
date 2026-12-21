import { InvoiceRegisterView } from "@/components/trade/invoice-register-view";
import { RequirePermission } from "@/components/workspace/require-permission";
export default function Page() { return <RequirePermission module="sales" action="view"><InvoiceRegisterView kind="sale"/></RequirePermission>; }
