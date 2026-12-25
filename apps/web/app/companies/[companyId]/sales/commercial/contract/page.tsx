import { CommercialView } from "@/components/trade/commercial-view";
import { RequirePermission } from "@/components/workspace/require-permission";

export default function Page() {
  return <RequirePermission module="commercial_contracts" action="view"><CommercialView /></RequirePermission>;
}
