'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { tradeDocumentsApi, type TradeDocument, type TradeDocumentScope, type TradeDocumentType } from '@/lib/api/trade-documents';
import type { OrderKind } from '@/lib/api/trade-orders';
import { oppositeDocumentType, tradeDocumentPageSize } from '@/lib/trade-documents';
import { tradeOrderKind } from '@/lib/trade-orders';

export function useTradeDocumentAccess(kind: OrderKind, documentType: TradeDocumentType) {
  const { can } = useCompany();
  const tradeModule = tradeOrderKind[kind].module;
  const movement = documentType === 'movement';
  const canView = can(tradeModule, 'view') && (!movement || can('inventory', 'view'));
  const canCreate = canView && can(movement ? 'inventory' : tradeModule, 'create') && can('warehouses', 'view');
  return { canView, canCreate, canViewOpposite: can(tradeModule, 'view') && (movement || can('inventory', 'view')) };
}

const scopeKey = ({ companyId, kind, orderId, documentType }: TradeDocumentScope) =>
  `${companyId}:${kind}:${orderId}:${documentType}`;

export function useTradeDocumentList(scope: TradeDocumentScope, page: number) {
  return useResource(`trade-documents:${scopeKey(scope)}:${page}`, (signal) =>
    tradeDocumentsApi.list(scope, tradeDocumentPageSize + 1, page * tradeDocumentPageSize, signal),
  );
}

export function useTradeDocument(scope: TradeDocumentScope, documentId: string) {
  return useResource(`trade-document:${scopeKey(scope)}:${documentId}`, (signal) =>
    tradeDocumentsApi.get(scope, documentId, signal),
  );
}

export function useOppositeTradeDocuments(scope: TradeDocumentScope, warehouseId: string | null, allWarehouses = false) {
  const opposite = { ...scope, documentType: oppositeDocumentType(scope.documentType) };
  const enabled = scope.orderId && (warehouseId || allWarehouses);
  return useResource(enabled ? `trade-document-references:${scopeKey(opposite)}:${warehouseId ?? 'all'}` : null, async (signal) => {
    const limit = 100;
    const documents: TradeDocument[] = [];
    const seen = new Set<string>();
    for (let offset = 0; ; offset += limit) {
      const page = await tradeDocumentsApi.list(opposite, limit, offset, signal, warehouseId ?? undefined);
      for (const document of page) {
        if (seen.has(document.id)) continue;
        documents.push(document);
        seen.add(document.id);
      }
      if (page.length < limit) return documents;
    }
  });
}

export function useTradeDocumentWarehouses(companyId: string, enabled = true) {
  const { access } = useCompany();
  const restricted = access?.branch_scope === 'selected';
  const branchIds = new Set(access?.branch_ids ?? []);
  return useResource(enabled ? `trade-warehouses:${companyId}:${restricted}:${access?.branch_ids.join(',') ?? ''}` : null, async (signal) => {
    const warehouses = await masterApi.list(companyId, 'warehouse', signal);
    return warehouses.filter((warehouse) => warehouse.is_active && (
      !warehouse.branch_id || !restricted || branchIds.has(warehouse.branch_id)
    ));
  });
}
