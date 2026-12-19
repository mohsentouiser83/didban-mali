import { CashOperationRecordView } from '@/components/treasury/cash-operation-record-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({ params }: { params: Promise<{ documentId: string }> }) {
  const { documentId } = await params;
  return <RequirePermission module="treasury" action="view"><CashOperationRecordView documentId={documentId} /></RequirePermission>;
}
