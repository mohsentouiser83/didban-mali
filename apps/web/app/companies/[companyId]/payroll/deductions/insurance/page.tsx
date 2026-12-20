import { DeductionView } from "@/components/payroll/deduction-view";
import { RequirePermission } from "@/components/workspace/require-permission";

export default function Page() {
  return <RequirePermission module="payroll" action="view"><DeductionView kind="insurance" /></RequirePermission>;
}
