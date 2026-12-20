'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi, warehouseLabel } from '@/lib/api/master-data';
import { stageTwoApi } from '@/lib/api/stage-two';
import type { InventoryDirection } from '@/lib/inventory-documents';

export function useInventoryDocuments(direction: InventoryDirection, type: string, page: number) {
  const {company: {company_id: id}, can} = useCompany();
  const query = new URLSearchParams({direction,limit:'26',offset:String(page*25)});
  if (type) query.set('document_type',type);
  const records = useResource(`stock-documents:${id}:${query}`, signal => stageTwoApi.stockDocuments(id,query,signal));
  const items = useResource(can('items','view') ? `inventory-items:${id}` : null, signal => masterApi.list(id,'item',signal));
  const warehouses = useResource(can('warehouses','view') ? `inventory-warehouses:${id}` : null, signal => masterApi.list(id,'warehouse',signal));
  return {records, items, warehouses,
    itemLabel: (key:string) => items.data?.find(row => row.id === key)?.name ?? key,
    warehouseLabel: (key:string) => warehouseLabel(warehouses.data ?? [], key),
  };
}
