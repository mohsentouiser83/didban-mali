'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { inventoryReviewApi, type Valuation } from '@/lib/api/inventory-review';
import { purchaseOperationsApi, type PurchaseCost } from '@/lib/api/purchase-operations';
import { inventoryOperationsApi, type LinkedPurchaseCost } from '@/lib/api/inventory-operations';
import { masterApi } from '@/lib/api/master-data';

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
  const {company:{company_id:id},can}=useCompany();
  const costAllowed=can('journals','view');
  const linkedAllowed=costAllowed&&can('purchasing','view');
  const records=useResource(`inventory-adjustments:${id}:${costAllowed}:${linkedAllowed}`,async signal=>{
    const [valuations,costs,linked]=await Promise.all([
      allPages(offset=>inventoryReviewApi.valuations(id,offset,signal)),
      costAllowed?allPages(offset=>purchaseOperationsApi.listCosts(id,offset,signal)):Promise.resolve([]),
      linkedAllowed?allPages(offset=>inventoryOperationsApi.linkedCosts(id,offset,signal),rows=>new Set(rows.map(row=>row.plan_digest)).size):Promise.resolve([]),
    ]);
    const groups=new Map<string,LinkedPurchaseCost[]>();
    for(const row of linked){
      const group=groups.get(row.plan_digest)??[];
      if(!group.some(member=>member.journal.id===row.journal.id))group.push(row);
      groups.set(row.plan_digest,group);
    }
    const rows:Adjustment[]=[...valuations.map(record=>({kind:'valuation' as const,record})),...costs.map(record=>({kind:'purchase' as const,record})),...Array.from(groups.values(),records=>({kind:'linked' as const,records}))];
    return rows.sort((a,b)=>adjustmentDate(b).localeCompare(adjustmentDate(a))||adjustmentId(a).localeCompare(adjustmentId(b)));
  });
  const items=useResource(can('items','view')?`inventory-items:${id}`:null,signal=>masterApi.list(id,'item',signal));
  const warehouses=useResource(can('warehouses','view')?`inventory-warehouses:${id}`:null,signal=>masterApi.list(id,'warehouse',signal));
  return {records,items,warehouses,costAllowed,linkedAllowed};
}
