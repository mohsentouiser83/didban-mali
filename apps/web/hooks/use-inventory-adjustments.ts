'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { inventoryReviewApi, type Valuation } from '@/lib/api/inventory-review';
import { purchaseOperationsApi, type PurchaseCost } from '@/lib/api/purchase-operations';
import { inventoryOperationsApi, type LinkedPurchaseCost } from '@/lib/api/inventory-operations';
import { useInventoryScope } from './use-inventory-scope';

export const adjustmentLabels = {
  write_down:'کاهش ارزش موجودی', reversal:'برگشت کاهش ارزش',
  purchase_cost:'هزینه‌های خرید و حمل', linked_cost:'اصلاح بهای تمام‌شده بین شعب',
} as const;
export type AdjustmentType=keyof typeof adjustmentLabels;
export type Adjustment =
  | {kind:'valuation'; record:Valuation}
  | {kind:'purchase'; record:PurchaseCost}
  | {kind:'linked'; records:LinkedPurchaseCost[]};

export function adjustmentType(row:Adjustment):AdjustmentType {
  return row.kind==='valuation'?row.record.action_kind:row.kind==='purchase'?'purchase_cost':'linked_cost';
}
export function adjustmentDate(row:Adjustment) {
  return row.kind==='valuation'?row.record.as_of:row.kind==='purchase'?row.record.cost_date:row.records[0].document_date;
}
export function adjustmentId(row:Adjustment) {
  return row.kind==='linked'?row.records[0].plan_digest:row.record.id;
}
export function adjustmentAmount(row:Adjustment) {
  return row.kind==='linked'?row.records[0].amount_irr:row.record.amount_irr;
}
export function adjustmentStatus(row:Adjustment) {
  if(row.kind==='linked')return row.records.every(member=>member.journal.status==='posted')?'posted':'draft';
  return row.record.status;
}
async function allPages<T>(load:(offset:number)=>Promise<T[]>,count:(rows:T[])=>number=rows=>rows.length) {
  const result:T[]=[];
  for(let offset=0;;offset+=26){
    const rows=await load(offset);
    result.push(...rows);
    if(count(rows)<26)return result;
  }
}
export function useInventoryAdjustments() {
  const { can } = useCompany();
  const scope = useInventoryScope();
  const { id, scoped, valid, warehouse } = scope;
  const valuationAllowed = can('stock_allowances', 'view');
  const costAllowed = !scoped && can('journals', 'view') && can('purchasing', 'view');
  const linkedAllowed = costAllowed && can('linked_purchase_costs', 'view');
  const records=useResource(valid ? `inventory-adjustments:${id}:${warehouse?.id}:${valuationAllowed}:${costAllowed}:${linkedAllowed}` : null,async signal=>{
    const [valuations,costs,linked]=await Promise.all([
      valuationAllowed ? allPages(offset=>inventoryReviewApi.valuations(id,offset,signal)) : Promise.resolve([]),
      costAllowed?allPages(offset=>purchaseOperationsApi.listCosts(id,offset,signal)):Promise.resolve([]),
      linkedAllowed?allPages(offset=>inventoryOperationsApi.linkedCosts(id,offset,signal),rows=>new Set(rows.map(row=>row.plan_digest)).size):Promise.resolve([]),
    ]);
    const applicable = warehouse ? valuations.filter(row => row.warehouse_id === warehouse.id) : valuations;
    const groups=new Map<string,LinkedPurchaseCost[]>();
    for(const row of linked){
      const group=groups.get(row.plan_digest)??[];
      if(!group.some(member=>member.journal.id===row.journal.id))group.push(row);
      groups.set(row.plan_digest,group);
    }
    const rows:Adjustment[]=[...applicable.map(record=>({kind:'valuation' as const,record})),...costs.map(record=>({kind:'purchase' as const,record})),...Array.from(groups.values(),records=>({kind:'linked' as const,records}))];
    return rows.sort((a,b)=>adjustmentDate(b).localeCompare(adjustmentDate(a))||adjustmentId(a).localeCompare(adjustmentId(b)));
  });
  return { ...scope, records, valuationAllowed, costAllowed, linkedAllowed };
}
