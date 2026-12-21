import { JournalRangeLocksView } from '@/components/ledger/journal-range-locks-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() { return <RequirePermission module="periods" action="view"><JournalRangeLocksView/></RequirePermission>; }
