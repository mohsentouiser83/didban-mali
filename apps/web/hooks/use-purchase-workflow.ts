'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { purchaseWorkflowApi, type PurchaseStatus } from '@/lib/api/purchase-workflow';
import { replenishmentApi } from '@/lib/api/replenishment';
import { orderPageSize } from '@/lib/trade-orders';

export function usePurchaseWorkflow(page: number, status: PurchaseStatus | '') {
  const { company: { company_id: id }, can } = useCompany();
  const canViewRequests = can('inventory', 'view');
  const rows = useResource(`purchase-workflow:${id}:${canViewRequests}:${page}:${status}`, signal =>
    purchaseWorkflowApi.list(id, orderPageSize + 1, page * orderPageSize, status, signal));
  const items = useResource(canViewRequests && can('items', 'view') ? `purchase-workflow-items:${id}` : null,
    signal => masterApi.list(id, 'item', signal));
  const warehouses = useResource(canViewRequests && can('warehouses', 'view') ? `purchase-workflow-warehouses:${id}` : null,
    signal => masterApi.list(id, 'warehouse', signal));
  return { rows, items, warehouses, canViewRequests };
}

export function usePurchaseRequisition(recordId: string) {
  const { company: { company_id: id } } = useCompany();
  return useResource(`purchase-requisition:${id}:${recordId}`, signal => replenishmentApi.get(id, recordId, signal));
}
