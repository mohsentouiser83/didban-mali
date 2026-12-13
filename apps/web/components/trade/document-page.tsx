'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { RequirePermission } from '@/components/workspace/require-permission';
import type { TradeDocumentScope, TradeDocumentType } from '@/lib/api/trade-documents';
import type { OrderKind } from '@/lib/api/trade-orders';
import { tradeOrderKind } from '@/lib/trade-orders';

import { DocumentEditorView } from './document-editor-view';
import { DocumentRecordView } from './document-record-view';

export function TradeDocumentPage({ kind, orderId, documentType, listPage, documentId }: {
  kind: OrderKind;
  orderId: string;
  documentType: TradeDocumentType;
  listPage: number;
  documentId?: string;
}) {
  const { company: { company_id: companyId } } = useCompany();
  const scope: TradeDocumentScope = { companyId, kind, orderId, documentType };
  const tradeModule = tradeOrderKind[kind].module;
  const movement = documentType === 'movement';
  const content = documentId ? <DocumentRecordView scope={scope} documentId={documentId} listPage={listPage} /> : (
    <RequirePermission module={movement ? 'inventory' : tradeModule} action="create">
      <RequirePermission module="warehouses" action="view">
        <DocumentEditorView scope={scope} listPage={listPage} />
      </RequirePermission>
    </RequirePermission>
  );

  return (
    <RequirePermission module={tradeModule} action="view">
      {movement ? <RequirePermission module="inventory" action="view">{content}</RequirePermission> : content}
    </RequirePermission>
  );
}
