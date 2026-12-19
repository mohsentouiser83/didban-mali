import { RequisitionsView } from '@/components/trade/requisitions-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() {
  return <RequirePermission module="purchasing" action="view"><RequirePermission module="inventory" action="view"><RequisitionsView /></RequirePermission></RequirePermission>;
}
