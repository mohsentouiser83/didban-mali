import { JournalListView } from '@/components/ledger/journal-list-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return (
    <RequirePermission module="journals" action="view">
      <JournalListView />
    </RequirePermission>
  );
}
