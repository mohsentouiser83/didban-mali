import { notFound } from 'next/navigation';

import { TradeDocumentPage } from '@/components/trade/document-page';
import { isTradeDocumentType } from '@/lib/trade-documents';
import { readOrderListPage } from '@/lib/trade-orders';

export default async function Page({ params, searchParams }: {
  params: Promise<{ orderId: string; documentType: string; documentId: string }>;
  searchParams: Promise<{ page?: string | string[] }>;
}) {
  const [{ orderId, documentType, documentId }, { page }] = await Promise.all([params, searchParams]);
  if (!isTradeDocumentType(documentType)) notFound();
  return <TradeDocumentPage kind="purchase" orderId={orderId} documentType={documentType} listPage={readOrderListPage(page)} documentId={documentId} />;
}
