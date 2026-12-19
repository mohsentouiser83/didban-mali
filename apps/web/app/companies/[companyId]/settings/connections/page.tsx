import { MessengerConnectionsView } from '@/components/company/messenger-connections-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="reports" action="view"><MessengerConnectionsView /></RequirePermission>;
}
