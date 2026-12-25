import { JournalListView } from '@/components/ledger/journal-list-view';
import { RequirePermission } from '@/components/workspace/require-permission';

import { journalPageSize } from '@/lib/api/journals';
import { getInitialJournals } from '@/lib/server-session';

export default async function Page({ params }: { params: Promise<{ companyId: string }> }) {
  const { companyId } = await params;
  const initial = await getInitialJournals(companyId, journalPageSize + 1);
  return (
    <RequirePermission module="journals" action="view">
      <JournalListView initial={initial} />
    </RequirePermission>
  );
}
