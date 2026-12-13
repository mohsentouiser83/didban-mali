import { JournalEditorView } from '@/components/ledger/journal-editor-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return (
    <RequirePermission module="journals" action="create">
      <JournalEditorView />
    </RequirePermission>
  );
}
