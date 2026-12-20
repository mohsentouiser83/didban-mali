import { CashOperationsView } from "@/components/treasury/cash-operations-view";
import { RequirePermission } from "@/components/workspace/require-permission";

export default function Page() {
  return <RequirePermission module="treasury" action="view"><CashOperationsView kind="petty_expense" /></RequirePermission>;
}
