import { CommercialView } from "@/components/trade/commercial-view";
import { RequirePermission } from "@/components/workspace/require-permission";

export default function Page() {
  return <RequirePermission module="sales" action="view"><CommercialView kind="credit-group" /></RequirePermission>;
}
