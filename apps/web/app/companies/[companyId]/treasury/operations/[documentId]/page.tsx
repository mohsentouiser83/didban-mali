import { notFound } from 'next/navigation';
import { CashOperationRecordView } from '@/components/treasury/cash-operation-record-view';
import { RequirePermission } from '@/components/workspace/require-permission';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function Page({ params }: { params: Promise<{ documentId: string }> }) {
  const { documentId } = await params;
  if (!UUID.test(documentId)) notFound();
  return <RequirePermission module="treasury_documents" action="view"><CashOperationRecordView documentId={documentId} /></RequirePermission>;
}
