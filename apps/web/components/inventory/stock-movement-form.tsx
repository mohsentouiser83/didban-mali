'use client';

import { useLayoutEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { DetailFields } from '@/components/ui/detail';
import { Panel, PanelTitle } from '@/components/ui/panel';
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

export function StockMovementForm({ action, row, warehouses, locationOnly, onBusy, onSaved }: {
  locationOnly?: boolean;
  action: Action;
  row: StockBalance;
  warehouses: MasterRecord[];
  onBusy: (busy: boolean) => void;
  onSaved: () => void;
}) {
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
  useLayoutEffect(() => {
    onBusy(busy);
    return () => onBusy(false);
  }, [busy, onBusy]);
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
    const errors = {
      ...(!iso && { document_date: 'تاریخ سند را وارد کنید.' }),
      ...(!qty || qty === '0' ? { quantity: 'مقدار مثبت وارد کنید.' } : {}),
      ...(action === 'transfer' && !destination && { destination_warehouse_id: 'انبار مقصد را انتخاب کنید.' }),
      ...(action === 'receive' && !transfer && { document_id: 'مرجع ارسال را انتخاب کنید.' }),
    };
    if (!iso || !qty || Object.keys(errors).length) return reject(errors);
    const basis={action,item_id:row.item_id,branch_id:row.branch_id,lot_id:row.lot_id,document_date:iso,quantity:qty,warehouse:row.warehouse_id,destination,transfer};
    const body={item_id:row.item_id,branch_id:row.branch_id,lot_id:row.lot_id,document_date:iso,quantity:qty,document_id:action==='receive'?transfer:documentKey(basis),line_id:lineKey(basis)};
    const response=await submit(()=>action==='transfer'?inventoryOperationsApi.transfer(id,{...body,source_warehouse_id:row.warehouse_id,destination_warehouse_id:destination}):action==='receive'?inventoryOperationsApi.receive(id,{...body,transit_warehouse_id:row.warehouse_id,destination_warehouse_id:row.warehouse_id}):inventoryOperationsApi.changeState(id,action,{...body,warehouse_id:row.warehouse_id}));
    if (response) setResult(response.inbound);
  }
  return <Panel className="grid min-w-0 grid-cols-1 gap-3 border border-border">
    <PanelTitle>{movementLabels[action]}</PanelTitle>
    {result ? <div role="status" className="space-y-3">
      <DetailFields fields={[
        ['مقدار ثبت‌شده', formatOrderQuantity(result.quantity), 'group'],
        ['ارزش گردش', formatOrderAmount(result.value_irr), 'amount'],
      ]} className="sm:grid-cols-2" />
      <Button onClick={onSaved}>ادامه</Button>
    </div> : <>
      <DetailFields fields={[
        ['انبار', warehouseLabel(warehouses, row.warehouse_id), 'warehouse'],
        ['موجودی', formatOrderQuantity(row.quantity), 'group'],
      ]} className="sm:grid-cols-2" />
      <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
        <TextField id="stock-movement-document_date" label="تاریخ (شمسی)" calendar required ltr value={date}
          disabled={busy} onChange={event => setDate(event.target.value)} error={fieldErrors.document_date} />
        <TextField id="stock-movement-quantity" label="مقدار" required value={quantity} disabled={busy}
          onChange={event => setQuantity(event.target.value)} error={fieldErrors.quantity} />
      </div>
      {action === 'transfer' && <SelectField id="stock-movement-destination_warehouse_id" label="انبار مقصد"
        required value={destination} placeholder="انتخاب" disabled={busy}
        options={warehouses.filter(w => w.is_active && w.id !== row.warehouse_id && (!w.branch_id || w.branch_id === row.branch_id)
          && (locationOnly === undefined || ((w.parent_warehouse_id ?? w.id) === root) === locationOnly))
          .map(w => ({ value: w.id, label: warehouseLabel(warehouses, w.id) }))}
        onChange={event => setDestination(event.target.value)} error={fieldErrors.destination_warehouse_id} />}
      {action === 'receive' && <SelectField id="stock-movement-document_id" label="مرجع ارسال" required value={transfer}
        placeholder="انتخاب" disabled={busy || history.loading || dispatches.loading}
        options={received.map(entry => ({ value: entry.source_document_id,
          label: `${formatDate(entry.document_date)} · ${formatOrderQuantity(entry.quantity)} · ${entry.source_document_id.slice(0,8)}` }))}
        onChange={event => setTransfer(event.target.value)} error={fieldErrors.document_id} />}
      {action === 'receive' && history.data && !received.length && <p className="text-sm text-muted">مرجع ارسال متناسب با این نوع رسید یافت نشد.</p>}
      {Boolean(history.error || dispatches.error) && <FormMessage>{errorMessage(history.error || dispatches.error)}</FormMessage>}
      <FormMessage>{formError}</FormMessage>
      <Button className="justify-self-end" busy={busy}
        disabled={action === 'receive' && (!received.length || history.loading || dispatches.loading)}
        onClick={() => void save()}>تأیید و ثبت گردش</Button>
    </>}
  </Panel>;
}
