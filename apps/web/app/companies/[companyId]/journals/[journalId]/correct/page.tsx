import { JournalRecordView } from '@/components/ledger/journal-record-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default async function Page({ params }: { params: Promise<{ journalId: string }> }) {
  const { journalId } = await params;
  return (
    <RequirePermission module="journals" action="create">
      <JournalRecordView journalId={journalId} mode="correct" />
    </RequirePermission>
  );
}
