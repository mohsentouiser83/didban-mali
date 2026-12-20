'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { inventoryOperationsApi } from '@/lib/api/inventory-operations';
import { warehouseLabel, type MasterRecord } from '@/lib/api/master-data';
import { stageTwoApi, type StockBalance } from '@/lib/api/stage-two';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

export type Action='transfer'|'receive'|'quarantine'|'release';
export const movementLabels={transfer:'ارسال به انبار یا محل دیگر',receive:'دریافت کالای در راه',quarantine:'انتقال به قرنطینه',release:'آزادسازی از قرنطینه'};

export function StockMovementDialog({action,row,warehouses,itemName,locationOnly,onClose,onSaved}:{locationOnly?:boolean;action:Action;row:StockBalance;warehouses:MasterRecord[];itemName:string;onClose:()=>void;onSaved:()=>void}) {
  const {company:{company_id:id}}=useCompany();
  const [date,setDate]=useState(journalDateInput);
  const [quantity,setQuantity]=useState('');
  const [destination,setDestination]=useState('');
  const sourceWarehouse=warehouses.find(w=>w.id===row.warehouse_id);
  const root=sourceWarehouse?.parent_warehouse_id??row.warehouse_id;
  const [transfer,setTransfer]=useState('');
  const [result,setResult]=useState<{quantity:string;value_irr:string}|null>(null);
  const documentKey=useTradeDraftRequestKey();
  const lineKey=useTradeDraftRequestKey();
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('stock-movement');
  const history=useResource(action==='receive'?`transit:${id}:${row.item_id}:${row.warehouse_id}:${row.lot_id}`:null,(signal)=>stageTwoApi.cardex(id,new URLSearchParams({item_id:row.item_id,warehouse_id:row.warehouse_id,stock_state:'in_transit',...(row.lot_id?{lot_id:row.lot_id}:{})}),signal));
  const dispatches=useResource(action==='receive'&&locationOnly!==undefined?`transfer-dispatches:${id}:${row.item_id}:${row.branch_id}`:null,(signal)=>stageTwoApi.cardex(id,new URLSearchParams({item_id:row.item_id,...(row.branch_id?{branch_id:row.branch_id}:{}),...(row.lot_id?{lot_id:row.lot_id}:{})}),signal));
  const received=(history.data??[]).filter((entry)=>{
    if(entry.direction!=='in'||entry.movement_kind!=='transfer_in'||entry.source_kind!=='inventory_transfer'||entry.branch_id!==row.branch_id||entry.lot_id!==row.lot_id)return false;
    if(locationOnly===undefined)return true;
    const dispatch=dispatches.data?.find(candidate=>candidate.source_document_id===entry.source_document_id&&candidate.source_line_id===entry.source_line_id&&candidate.direction==='out'&&candidate.source_kind==='inventory_transfer');
    if(!dispatch)return false;
    const origin=warehouses.find(w=>w.id===dispatch.warehouse_id);
    return ((origin?.parent_warehouse_id??dispatch.warehouse_id)===root)===locationOnly;
  });
  async function save(){
    const iso=journalDateToIso(date),qty=parseOrderDecimal(quantity);
    if(!iso||!qty||qty==='0'||(action==='transfer'&&!destination)||(action==='receive'&&!transfer))return reject({quantity:'تاریخ، مقدار و مقصد یا مرجع انتقال را بررسی کنید.'});
    const basis={action,item_id:row.item_id,branch_id:row.branch_id,lot_id:row.lot_id,document_date:iso,quantity:qty,warehouse:row.warehouse_id,destination,transfer};
    const body={item_id:row.item_id,branch_id:row.branch_id,lot_id:row.lot_id,document_date:iso,quantity:qty,document_id:action==='receive'?transfer:documentKey(basis),line_id:lineKey(basis)};
    const response=await submit(()=>action==='transfer'?inventoryOperationsApi.transfer(id,{...body,source_warehouse_id:row.warehouse_id,destination_warehouse_id:destination}):action==='receive'?inventoryOperationsApi.receive(id,{...body,transit_warehouse_id:row.warehouse_id,destination_warehouse_id:row.warehouse_id}):inventoryOperationsApi.changeState(id,action,{...body,warehouse_id:row.warehouse_id}));
    if(response)setResult(response.inbound);
  }
  return <Dialog open title={movementLabels[action]} onClose={()=>{if(!busy){if(result)onSaved();else onClose();}}} footer={result?<Button onClick={onSaved}>بستن</Button>:<Button busy={busy} disabled={action==='receive'&&(!received.length||history.loading||dispatches.loading)} onClick={()=>void save()}>تأیید و ثبت گردش</Button>}>
    <div className="space-y-3">
      <p>{itemName} · {warehouseLabel(warehouses,row.warehouse_id)} · {formatOrderQuantity(row.quantity)}</p>
      {result?<p role="status">گردش ثبت شد. مقدار {formatOrderQuantity(result.quantity)}، ارزش {formatOrderAmount(result.value_irr)}</p>:<>

        <TextField id="stock-movement-document_date" label="تاریخ (شمسی)" calendar required ltr value={date} onChange={(e)=>setDate(e.target.value)} error={fieldErrors.document_date}/>
        <TextField id="stock-movement-quantity" label="مقدار" required value={quantity} onChange={(e)=>setQuantity(e.target.value)} error={fieldErrors.quantity}/>
        {action==='transfer'?<SelectField id="stock-movement-destination_warehouse_id" label="انبار مقصد" required value={destination} placeholder="انتخاب" options={warehouses.filter((w)=>w.is_active&&w.id!==row.warehouse_id&&(!w.branch_id||w.branch_id===row.branch_id)&&(locationOnly===undefined||((w.parent_warehouse_id??w.id)===root)===locationOnly)).map((w)=>({value:w.id,label:warehouseLabel(warehouses,w.id)}))} onChange={(e)=>setDestination(e.target.value)} error={fieldErrors.destination_warehouse_id}/>:null}
        {action==='receive'?<SelectField id="stock-movement-transfer" label="مرجع ارسال" required value={transfer} placeholder="انتخاب" disabled={history.loading||dispatches.loading} options={received.map((entry)=>({value:entry.source_document_id,label:`${formatDate(entry.document_date)} · ${formatOrderQuantity(entry.quantity)} · ${entry.source_document_id.slice(0,8)}`}))} onChange={(e)=>setTransfer(e.target.value)} error={fieldErrors.document_id}/>:null}
        {action==='receive'&&history.data&&!received.length?<p className="text-sm text-muted">مرجع ارسال متناسب با این نوع رسید یافت نشد.</p>:null}
        {history.error||dispatches.error?<FormMessage>{errorMessage(history.error||dispatches.error)}</FormMessage>:null}<FormMessage>{formError}</FormMessage>
      </>}
    </div>
  </Dialog>;
}
