'use client';

import { useSearchParams } from 'next/navigation';
import { useCompany } from '@/components/workspace/company-access-provider';
import { masterApi, warehouseLabel } from '@/lib/api/master-data';
import { useResource } from './use-resource';

export function useInventoryScope() {
  const { company: { company_id: id }, can } = useCompany();
  const params = useSearchParams();
  const warehouseId = params.get('warehouse_id');
  const items = useResource(can('items', 'view') ? `inventory-items:${id}` : null, signal => masterApi.stockItems(id, signal));
  const warehouses = useResource(can('warehouses', 'view') ? `inventory-warehouses:${id}` : null, signal => masterApi.list(id, 'warehouse', signal));
  const warehouse = warehouses.data?.find(row => row.id === warehouseId);
  const scoped = warehouseId !== null;
  const valid = !scoped || (params.getAll('warehouse_id').length === 1 && Boolean(warehouse));
  const description = warehouse ? warehouseLabel(warehouses.data ?? [], warehouse.id) : undefined;
  return { id, params, items, warehouses, warehouse, scoped, valid, description };
}

export function useInventoryCardex() {
  const scope = useInventoryScope();
  const query = new URLSearchParams();
  for (const key of ['warehouse_id', 'item_id', 'start_date', 'end_date', 'branch_id', 'stock_state', 'lot_id']) {
    const value = scope.params.get(key);
    if (value) query.set(key, value);
  }
  return { ...scope, query };
}
