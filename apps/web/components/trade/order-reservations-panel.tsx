'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { inventoryOperationsApi, type Reservation } from '@/lib/api/inventory-operations';
import { stageTwoApi } from '@/lib/api/stage-two';
import { masterApi, warehouseLabel } from '@/lib/api/master-data';
import type { Order } from '@/lib/api/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

export function OrderReservationsPanel({order}:{order:Order}) {
  const {company:{company_id:id},can}=useCompany();
  const [adding,setAdding]=useState(false);
  const [releasing,setReleasing]=useState<Reservation|null>(null);
  const records=useResource(`order-reservations:${id}:${order.id}`,(signal)=>inventoryOperationsApi.reservations(id,order.id,signal));
  const warehouses=useResource(can('warehouses','view')?`reservation-warehouses:${id}`:null,(signal)=>masterApi.list(id,'warehouse',signal));
  const {busy,formError,submit}=useFormSubmit('reservation-release');
  return <Panel className="space-y-3" aria-label="رزرو موجودی">
    <div className="flex justify-between gap-2"><PanelTitle>رزرو موجودی</PanelTitle>{order.status==='approved'&&can('inventory','create')&&can('warehouses','view')?<Button variant="secondary" onClick={()=>setAdding(true)}>رزرو کالا</Button>:null}</div>
    {records.loading && !records.data ? <SkeletonRows/> : records.error ?
      <ErrorState message={errorMessage(records.error)} action={<Button variant="secondary" onClick={records.reload}>تلاش دوباره</Button>}/> :
      <Table caption="رزرو‌های سفارش" onBatchComplete={records.reload} emptyContent={<EmptyState title="رزروی برای سفارش ثبت نشده است." />}>
        <THead><tr><TH>کالا</TH><TH>انبار</TH><TH>رزرو</TH><TH>مصرف‌شده</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
        <tbody>{records.data?.map(record => {
          const item = order.lines.find(line => line.id === record.order_line_id)?.item_name ?? record.item_id;
          const warehouse = warehouseLabel(warehouses.data ?? [], record.warehouse_id);
          const quantity = formatOrderQuantity(record.quantity);
          const canRelease = record.status === 'active' && can('stock_reservations', 'edit');
          return <TR key={record.id} batch={canRelease ? {
            label: `${item}، ${warehouse}، ${quantity}`,
            version: record.version,
            actions: [{
              id: 'release', label: 'آزادسازی رزرو', description: 'ماندهٔ مصرف‌نشدهٔ رزروهای انتخاب‌شده آزاد می‌شود.',
              run: () => inventoryOperationsApi.releaseReservation(id, record),
            }],
          } : undefined}>
            <TD>{item}</TD><TD>{warehouse}</TD><TD>{quantity}</TD><TD>{formatOrderQuantity(record.consumed_quantity)}</TD>
            <TD>{record.status === 'active' ? 'فعال' : record.status === 'consumed' ? 'مصرف‌شده' : 'آزاد‌شده'}</TD>
            <TD className="w-px whitespace-nowrap text-end">
              <RowActions label={`عملیات ${item}`} actions={canRelease ? [
                { id: 'release', label: 'آزادسازی', onSelect: () => setReleasing(record) },
              ] : []}/>
            </TD>
          </TR>;
        })}</tbody>
      </Table>}
    <DialogPresence>{adding?<ReservationEditor order={order} onClose={()=>setAdding(false)} onSaved={()=>{setAdding(false);records.reload();}}/>:null}</DialogPresence>
    <DialogPresence>{releasing?<Dialog open title="آزادسازی رزرو" onClose={()=>{if(!busy)setReleasing(null);}} footer={<Button busy={busy} onClick={async()=>{const result=await submit(()=>inventoryOperationsApi.releaseReservation(id,releasing));if(result){setReleasing(null);records.reload();}}}>تأیید آزادسازی</Button>}><p>رزرو {formatOrderQuantity(releasing.quantity)} واحد آزاد می‌شود.</p><FormMessage>{formError}</FormMessage></Dialog>:null}</DialogPresence>
  </Panel>;
}

function ReservationEditor({order,onClose,onSaved}:{order:Order;onClose:()=>void;onSaved:()=>void}) {
  const {company:{company_id:id}}=useCompany();
  const [lineId,setLineId]=useState('');
  const [position,setPosition]=useState('');
  const [quantity,setQuantity]=useState('');
  const line=order.lines.find((row)=>row.id===lineId);
  const warehouses=useResource(`reservation-options:${id}`,(signal)=>masterApi.list(id,'warehouse',signal));
  const balances=useResource(line?`reserve-balance:${id}:${line.item_id}`:null,(signal)=>stageTwoApi.balances(id,new URLSearchParams({item_id:line!.item_id,limit:'200'}),signal));
  const lots=useResource(line?`reserve-lots:${id}:${line.item_id}`:null,(signal)=>inventoryOperationsApi.lots(id,line!.item_id,signal));
  const positions=(balances.data??[]).filter((row)=>row.ownership==='owned'&&row.stock_state==='available'&&Number(row.sellable_quantity)>0&&(!order.branch_id||row.branch_id===order.branch_id));
  const stock=positions.find((row)=>`${row.warehouse_id}:${row.branch_id}:${row.lot_id}`===position);
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('reservation');
  async function save(){
    const qty=parseOrderDecimal(quantity);
    if(!line||!stock||!qty||qty==='0')return reject({quantity:'ردیف، موجودی و مقدار مثبت را انتخاب کنید.'});
    const result=await submit(()=>inventoryOperationsApi.reserve(id,{order_id:order.id,order_line_id:line.id,item_id:line.item_id,warehouse_id:stock.warehouse_id,branch_id:stock.branch_id,lot_id:stock.lot_id,quantity:qty}));
    if(result)onSaved();
  }
  return <Dialog open title="رزرو موجودی" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت رزرو</Button>}>
    <div className="flex flex-col gap-3">
      <SelectField id="reservation-order_line_id" label="ردیف سفارش" required value={lineId} placeholder="انتخاب" options={order.lines.map((row)=>({value:row.id,label:row.item_name}))} onChange={(e)=>{setLineId(e.target.value);setPosition('');}} error={fieldErrors.order_line_id}/>
      <SelectField id="reservation-position" label="موجودی قابل فروش" required value={position} placeholder="انتخاب" disabled={balances.loading} options={positions.map((row)=>({value:`${row.warehouse_id}:${row.branch_id}:${row.lot_id}`,label:`${warehouseLabel(warehouses.data??[],row.warehouse_id)} · ${row.lot_id?lots.data?.find((lot)=>lot.id===row.lot_id)?.lot_code??row.lot_id+' · ':''}${formatOrderQuantity(row.sellable_quantity)}`}))} onChange={(e)=>setPosition(e.target.value)} error={fieldErrors.warehouse_id}/>
      <TextField id="reservation-quantity" label="مقدار رزرو" required value={quantity} onChange={(e)=>setQuantity(e.target.value)} error={fieldErrors.quantity}/>
      {balances.error?<FormMessage>{errorMessage(balances.error)}</FormMessage>:null}<FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
