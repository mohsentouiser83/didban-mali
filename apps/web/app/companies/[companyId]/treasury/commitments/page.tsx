import { CommitmentsView } from '@/components/treasury/commitments-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() {
  return <RequirePermission module="treasury_commitments" action="view"><CommitmentsView /></RequirePermission>;
}
