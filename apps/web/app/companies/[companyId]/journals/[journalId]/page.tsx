import { JournalRecordView } from '@/components/ledger/journal-record-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default async function Page({ params, searchParams }: { params: Promise<{ journalId: string }>; searchParams: Promise<{ version?: string }> }) {
  const { journalId } = await params;
  const { version } = await searchParams;
  const number = version && /^\d+$/.test(version) ? Number(version) : undefined;
  const initialVersion = number && Number.isSafeInteger(number) && number > 0 ? number : undefined;
  return (
    <RequirePermission module="journals" action="view">
      <JournalRecordView journalId={journalId} initialVersion={initialVersion} />
    </RequirePermission>
  );
}
