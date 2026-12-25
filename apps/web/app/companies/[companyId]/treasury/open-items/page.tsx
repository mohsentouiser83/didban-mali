import { OpenItemsView } from '@/components/trade/open-items-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="settlements" action="view">
    <RequirePermission module="counterparties" action="view">
      <OpenItemsView />
    </RequirePermission>
  </RequirePermission>;
}
