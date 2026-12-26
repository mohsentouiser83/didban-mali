import { TransferRecordView } from '@/components/treasury/transfer-record-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default async function Page({ params }: { params: Promise<{ transferId: string }> }) {
  const { transferId } = await params;
  return <RequirePermission module="treasury_transfers" action="view"><TransferRecordView transferId={transferId} /></RequirePermission>;
}
