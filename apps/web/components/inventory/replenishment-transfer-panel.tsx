'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { inventoryOperationsApi } from '@/lib/api/inventory-operations';
import type { MasterRecord } from '@/lib/api/master-data';
import { replenishmentApi, type TransferSuggestion } from '@/lib/api/replenishment';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { formatOrderQuantity } from '@/lib/trade-orders';

export function ReplenishmentTransferPanel({items,warehouses,date,onChanged}:{items:MasterRecord[];warehouses:MasterRecord[];date:string;onChanged:()=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [selected,setSelected]=useState<TransferSuggestion|null>(null);
  const result=useResource(`replenish-transfers:${id}:${date}`,(signal)=>replenishmentApi.transfers(id,'',date,signal));
  const document=useTradeDraftRequestKey(),line=useTradeDraftRequestKey();
  const {busy,formError,submit}=useFormSubmit('replenishment-transfer');
  const warehouse=(value:string)=>warehouses.find((row)=>row.id===value)?.name??value;
  async function send(){if(!selected)return;const basis={...selected,date};const response=await submit(()=>inventoryOperationsApi.transfer(id,{document_id:document(basis),line_id:line(basis),document_date:date,item_id:selected.item_id,branch_id:selected.branch_id,lot_id:selected.lot_id,quantity:selected.quantity,source_warehouse_id:selected.source_warehouse_id,destination_warehouse_id:selected.destination_warehouse_id}));if(response){setSelected(null);result.reload();onChanged();}}
  return <Panel className="space-y-3" aria-label="پیشنهاد انتقال"><PanelTitle>پیشنهاد انتقال بین انبار‌ها</PanelTitle>
    {result.loading?<SkeletonRows/>:result.error?<ErrorState message={errorMessage(result.error)}/>:<Table caption="پیشنهاد‌های انتقال" emptyContent={<EmptyState title="پیشنهاد انتقال موجود نیست." />}><THead><tr><TH type="options">کالا</TH><TH>مبدا</TH><TH>مقصد</TH><TH>مقدار</TH><TH>انقضا</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{result.data?.length ? result.data.map((row,index)=><TR key={index}><TD>{items.find(item=>item.id===row.item_id)?.name??row.item_id}</TD><TD>{warehouse(row.source_warehouse_id)}</TD><TD>{warehouse(row.destination_warehouse_id)}</TD><TD>{formatOrderQuantity(row.quantity)}</TD><TD>{row.expires_on?formatDate(row.expires_on):'نامشخص'}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${items.find(item=>item.id===row.item_id)?.name??row.item_id}، ${warehouse(row.destination_warehouse_id)}`} actions={[...(can('inventory','create') ? [{ id: 'review', label: "بازبینی انتقال", onSelect: ()=>setSelected(row) }] : [])]}/></TD></TR>) : null}</tbody></Table>}
    <DialogPresence>{selected?<Dialog open title="بازبینی پیشنهاد انتقال" onClose={()=>{if(!busy)setSelected(null);}} footer={<Button busy={busy} onClick={()=>void send()}>تأیید ارسال</Button>}><p>{formatOrderQuantity(selected.quantity)} واحد از {warehouse(selected.source_warehouse_id)} به {warehouse(selected.destination_warehouse_id)} ارسال می‌شود.</p><FormMessage>{formError}</FormMessage></Dialog>:null}</DialogPresence>
  </Panel>;
}
