'use client';

import { useState } from 'react';
import { DetailFields } from '@/components/ui/detail';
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
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { inventoryReviewApi, type Consignment } from '@/lib/api/inventory-review';
import { inventoryOperationsApi } from '@/lib/api/inventory-operations';
import { masterApi, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';
import { InventoryPagination } from './inventory-pagination';

export function ConsignmentsPanel({intendedDirection}:{intendedDirection:'in'|'out'}){
  const {company:{company_id:id},can}=useCompany();
  const [page,setPage]=useState(0),[adding,setAdding]=useState(false),[selected,setSelected]=useState<Consignment|null>(null);
  const records=useResource(`consignments:${id}:${page}`,(signal)=>inventoryReviewApi.consignments(id,page*25,signal));
  const items=useResource(can('items','view')?`consignment-items:${id}`:null,(signal)=>masterApi.stockItems(id, signal));
  const warehouses=useResource(can('warehouses','view')?`consignment-warehouses:${id}`:null,(signal)=>masterApi.list(id,'warehouse',signal));
  const parties=useResource(can('counterparties','view')?`consignment-owners:${id}`:null,(signal)=>masterApi.list(id,'counterparty',signal));
  return <Panel className="space-y-3"><div className="flex justify-between gap-2"><PanelTitle>کالای امانی دریافتی</PanelTitle>{intendedDirection==='in'&&can('inventory','create')&&can('items','view')&&can('warehouses','view')&&can('counterparties','view')?<Button onClick={()=>setAdding(true)}>ثبت امانت</Button>:null}</div>
    {records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)}/>:<Table caption="امانت‌ها" emptyContent={<EmptyState title="امانتی ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>کالا</TH><TH>مالک</TH><TH>انبار</TH><TH>مقدار قرارداد</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{records.data?.length ? records.data.slice(0,25).map((row)=><TR key={row.id} detail={() => setSelected(row)}><TD>{row.reference}</TD><TD>{items.data?.find((item)=>item.id===row.item_id)?.name??row.item_id}</TD><TD>{parties.data?.find((party)=>party.id===row.owner_id)?.name??row.owner_id}</TD><TD>{warehouses.data?.find((warehouse)=>warehouse.id===row.warehouse_id)?.name??row.warehouse_id}</TD><TD>{formatOrderQuantity(row.quantity)}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.reference}`} actions={[{ id: 'history', label: "گردش امانت", onSelect: ()=>setSelected(row) }]}/></TD></TR>) : null}</tbody></Table>}
    <InventoryPagination page={page} count={records.data?.length??0} onPage={setPage}/>
    <DialogPresence>{adding?<ConsignmentEditor items={items.data??[]} warehouses={warehouses.data??[]} parties={parties.data??[]} onClose={()=>setAdding(false)} onSaved={(row)=>{setAdding(false);setSelected(row);records.reload();}}/>:null}</DialogPresence>
    <DialogPresence>{selected?<ConsignmentHistory intendedDirection={intendedDirection} record={selected} onClose={()=>setSelected(null)}/>:null}</DialogPresence>
  </Panel>;
}
function ConsignmentEditor({items,warehouses,parties,onClose,onSaved}:{items:MasterRecord[];warehouses:MasterRecord[];parties:MasterRecord[];onClose:()=>void;onSaved:(row:Consignment)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [item,setItem]=useState(''),[warehouse,setWarehouse]=useState(''),[owner,setOwner]=useState(''),[quantity,setQuantity]=useState(''),[reference,setReference]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('consignment');
  async function save(){const qty=parseOrderDecimal(quantity);if(!item||!warehouse||!owner||!qty||qty==='0'||!reference.trim())return reject({reference:'اطلاعات سند امانت را کامل کنید.'});const result=await submit(()=>inventoryReviewApi.createConsignment(id,{item_id:item,warehouse_id:warehouse,owner_id:owner,quantity:qty,reference:reference.trim()}));if(result)onSaved(result);}
  const options=(rows:MasterRecord[])=>rows.filter((row)=>row.is_active).map((row)=>({value:row.id,label:row.name}));
  return <Dialog open title="ثبت امانت" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت</Button>}><div className="space-y-3">
    <SelectField id="consignment-item_id" label="کالا" required value={item} placeholder="انتخاب" options={options(items)} onChange={(e)=>setItem(e.target.value)} error={fieldErrors.item_id}/><SelectField id="consignment-owner_id" label="مالک کالا" required value={owner} placeholder="انتخاب" options={options(parties)} onChange={(e)=>setOwner(e.target.value)} error={fieldErrors.owner_id}/><SelectField id="consignment-warehouse_id" label="انبار" required value={warehouse} placeholder="انتخاب" options={options(warehouses)} onChange={(e)=>setWarehouse(e.target.value)} error={fieldErrors.warehouse_id}/><TextField id="consignment-quantity" label="مقدار قرارداد" required value={quantity} onChange={(e)=>setQuantity(e.target.value)} error={fieldErrors.quantity}/><TextField id="consignment-reference" label="مرجع" required value={reference} onChange={(e)=>setReference(e.target.value)} error={fieldErrors.reference}/><FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
function ConsignmentHistory({intendedDirection,record,onClose}:{intendedDirection:'in'|'out';record:Consignment;onClose:()=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [direction,setDirection]=useState<'in'|'out'|null>(intendedDirection),[date,setDate]=useState(journalDateInput),[quantity,setQuantity]=useState(''),[lot,setLot]=useState('');
  const records=useResource(`consignment-history:${id}:${record.id}`,(signal)=>inventoryReviewApi.consignmentMovements(id,record.id,signal));
  const lots=useResource(`consignment-lots:${id}:${record.item_id}`,(signal)=>inventoryOperationsApi.lots(id,record.item_id,signal));
  const key=useTradeDraftRequestKey();
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('consignment-movement');
  async function save(){const document_date=journalDateToIso(date),qty=parseOrderDecimal(quantity);if(!direction||!document_date||!qty||qty==='0')return reject({quantity:'تاریخ و مقدار را بررسی کنید.'});const body={direction,document_date,quantity:qty,lot_id:lot||null};const moved=await submit(()=>inventoryReviewApi.moveConsignment(id,record.id,body,key({...body,history:records.data?.length??0})));if(moved){setQuantity('');setDirection(null);records.reload();}}
  return <Dialog open placement="end" title={record.reference} onClose={()=>{if(!busy)onClose();}}><div className="space-y-4">
    <DetailFields fields={[
      ['مقدار قرارداد', formatOrderQuantity(record.quantity), 'group'],
      ['وضعیت', record.status === 'active' ? 'فعال' : record.status === 'closed' ? 'بسته‌شده' : record.status, 'status'],
    ]} className="sm:grid-cols-2" />
    {records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)}/>:<Table caption="گردش امانی" emptyContent={<EmptyState title="گردشی ثبت نشده است." />}><THead><tr><TH>شماره سند</TH><TH>تاریخ</TH><TH>نوع</TH><TH>مقدار</TH><TH>ارزش</TH></tr></THead><tbody>{records.data?.length ? records.data.map((row)=><TR key={row.id}><TD><bdi dir="ltr">{row.number ?? '—'}</bdi></TD><TD>{formatDate(row.document_date)}</TD><TD>{row.direction==='in'?'ورود':'خروج'}</TD><TD>{formatOrderQuantity(row.quantity)}</TD><TD>{formatOrderAmount(row.value_irr)}</TD></TR>) : null}</tbody></Table>}
    {can('inventory','create')?<><div className="flex flex-wrap gap-2">{intendedDirection==='in'&&<Button variant={direction==='in'?'soft':'secondary'} aria-pressed={direction==='in'} disabled={busy} onClick={()=>setDirection('in')}>دریافت از مالک</Button>}{intendedDirection==='out'&&<Button variant={direction==='out'?'soft':'secondary'} aria-pressed={direction==='out'} disabled={busy} onClick={()=>setDirection('out')}>بازگشت به مالک</Button>}</div>{direction&&<><TextField id="consignment-movement-document_date" label="تاریخ (شمسی)" calendar required ltr value={date} onChange={(e)=>setDate(e.target.value)} error={fieldErrors.document_date}/><TextField id="consignment-movement-quantity" label="مقدار" required value={quantity} onChange={(e)=>setQuantity(e.target.value)} error={fieldErrors.quantity}/>{lots.data?.length?<SelectField id="consignment-movement-lot_id" label="سری / بچ" value={lot} options={[{value:'',label:'بدون سری'},...lots.data.map((row)=>({value:row.id,label:row.lot_code}))]} onChange={(e)=>setLot(e.target.value)}/>:null}<FormMessage>{formError}</FormMessage><Button busy={busy} onClick={()=>void save()}>{direction==='in'?'ثبت دریافت':'ثبت بازگشت'}</Button></>}</>:null}
  </div></Dialog>;
}
