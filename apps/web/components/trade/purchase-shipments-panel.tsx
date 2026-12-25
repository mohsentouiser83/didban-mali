'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { purchaseOperationsApi, type Shipment, type ShipmentEventKind } from '@/lib/api/purchase-operations';
import { tradeDocumentsApi } from '@/lib/api/trade-documents';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

const eventLabels:Record<ShipmentEventKind,string>={dispatched:'ارسال',arrived:'ورود محموله',customs_filed:'اظهار گمرکی',customs_cleared:'ترخیص گمرکی',receipt_linked:'اتصال رسید انبار',cancelled:'لغو محموله'};
export function PurchaseShipmentsPanel({orderId}:{orderId:string}){
  const {company:{company_id:id},can}=useCompany();
  const [adding,setAdding]=useState(false),[selected,setSelected]=useState<Shipment|null>(null);
  const shipments=useResource(`order-shipments:${id}:${orderId}`,(signal)=>purchaseOperationsApi.shipments(id,orderId,signal));
  return <Panel className="space-y-3" aria-label="محموله‌های خرید"><div className="flex justify-between gap-2"><PanelTitle>محموله و گمرک</PanelTitle>{can('purchasing','create')?<Button variant="secondary" onClick={()=>setAdding(true)}>ثبت محموله</Button>:null}</div>
    {shipments.loading?<SkeletonRows/>:shipments.error?<ErrorState message={errorMessage(shipments.error)}/>:<Table caption="محموله‌های سفارش" emptyContent={<EmptyState title="محموله‌ای ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>حامل</TH><TH>سند حمل</TH><TH>تاریخ</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{shipments.data?.length ? shipments.data.map((shipment)=><TR key={shipment.id} detail={() => setSelected(shipment)}><TD>{shipment.reference}{shipment.number && <> · <bdi dir="ltr">{shipment.number}</bdi></>}</TD><TD>{shipment.carrier}</TD><TD>{shipment.transport_reference}</TD><TD>{formatDate(shipment.opened_on)}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${shipment.reference}`} actions={[{ id: 'history', label: "رویداد‌ها", onSelect: ()=>setSelected(shipment) }]}/></TD></TR>) : null}</tbody></Table>}
    <DialogPresence>{adding?<ShipmentEditor orderId={orderId} onClose={()=>setAdding(false)} onSaved={(row)=>{setAdding(false);setSelected(row);shipments.reload();}}/>:null}</DialogPresence>
    <DialogPresence>{selected?<ShipmentEvents orderId={orderId} shipment={selected} onClose={()=>setSelected(null)} onUpdated={shipments.reload}/>:null}</DialogPresence>
  </Panel>;
}
function ShipmentEditor({orderId,onClose,onSaved}:{orderId:string;onClose:()=>void;onSaved:(row:Shipment)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [reference,setReference]=useState(''),[carrier,setCarrier]=useState(''),[transport,setTransport]=useState(''),[date,setDate]=useState(journalDateInput),[evidence,setEvidence]=useState('');
  const key=useTradeDraftRequestKey();const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('shipment');
  async function save(){const opened_on=journalDateToIso(date);if(!reference.trim()||!carrier.trim()||!transport.trim()||!opened_on||!evidence.trim())return reject({reference:'اطلاعات محموله را کامل کنید.'});const body={reference:reference.trim(),carrier:carrier.trim(),transport_reference:transport.trim(),opened_on,evidence:evidence.trim()};const row=await submit(()=>purchaseOperationsApi.createShipment(id,orderId,body,key(body)));if(row)onSaved(row);}
  return <Dialog open title="ثبت محموله خرید" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت محموله</Button>}><div className="space-y-3"><TextField id="shipment-reference" label="مرجع محموله" required value={reference} onChange={(e)=>setReference(e.target.value)} error={fieldErrors.reference}/><TextField id="shipment-carrier" label="حامل" required value={carrier} onChange={(e)=>setCarrier(e.target.value)} error={fieldErrors.carrier}/><TextField id="shipment-transport_reference" label="سند حمل" required value={transport} onChange={(e)=>setTransport(e.target.value)} error={fieldErrors.transport_reference}/><TextField id="shipment-opened_on" label="تاریخ (شمسی)" calendar required ltr value={date} onChange={(e)=>setDate(e.target.value)} error={fieldErrors.opened_on}/><TextField id="shipment-evidence" label="مدرک محموله" required value={evidence} onChange={(e)=>setEvidence(e.target.value)} error={fieldErrors.evidence}/><FormMessage>{formError}</FormMessage></div></Dialog>;
}
function ShipmentEvents({orderId,shipment,onClose,onUpdated}:{orderId:string;shipment:Shipment;onClose:()=>void;onUpdated:()=>void}){
  const {company:{company_id:id},can}=useCompany();
  const detail=useResource(`shipment:${id}:${orderId}:${shipment.id}`,(signal)=>purchaseOperationsApi.shipment(id,orderId,shipment.id,signal));
  const receipts=useResource(can('inventory','view')?`shipment-receipts:${id}:${orderId}`:null,(signal)=>tradeDocumentsApi.list({companyId:id,kind:'purchase',orderId,documentType:'movement'},100,0,signal));
  const [kind,setKind]=useState<ShipmentEventKind|null>(null),[date,setDate]=useState(journalDateInput),[reference,setReference]=useState(''),[evidence,setEvidence]=useState(''),[receipt,setReceipt]=useState('');
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('shipment-event');
  async function append(){const occurred_on=journalDateToIso(date);if(!kind||!detail.data||!occurred_on||!reference.trim()||!evidence.trim()||(kind==='receipt_linked'&&!receipt))return reject({reference:'تاریخ و مستند رویداد را کامل کنید.'});const row=await submit(()=>purchaseOperationsApi.appendEvent(id,orderId,shipment.id,{version:detail.data!.version,kind,occurred_on,reference:reference.trim(),evidence:evidence.trim(),receipt_id:kind==='receipt_linked'?receipt:null}));if(row){detail.reload();onUpdated();setReference('');setEvidence('');setKind(null);setReceipt('');}}
  return <Dialog open placement="end" title={shipment.reference} onClose={()=>{if(!busy)onClose();}}><div className="space-y-4">
    {detail.loading?<SkeletonRows/>:detail.error?<ErrorState message={errorMessage(detail.error)}/>:detail.data?<><p>{detail.data.evidence}</p><Table caption="رویداد‌های حمل و گمرک"><THead><tr><TH>رویداد</TH><TH>تاریخ</TH><TH>مرجع</TH><TH>مدرک</TH></tr></THead><tbody>{detail.data.events.map((row)=><TR key={row.version}><TD>{eventLabels[row.kind]}</TD><TD>{formatDate(row.occurred_on)}</TD><TD>{row.reference}</TD><TD>{row.evidence}{row.receipt_id?<TableDataLink href={`/companies/${id}/purchases/${orderId}/documents/movement/${row.receipt_id}`}>رسید انبار</TableDataLink>:null}</TD></TR>)}</tbody></Table></>:null}
    {detail.data&&can('purchasing','create')&&!detail.data.events.some((row)=>row.kind==='cancelled')?<><div className="flex flex-wrap gap-2" role="group" aria-label="ثبت رویداد جدید">{Object.entries(eventLabels).map(([value,label])=><Button key={value} variant={kind===value?'soft':'secondary'} aria-pressed={kind===value} disabled={busy} onClick={()=>setKind(value as ShipmentEventKind)}>{label}</Button>)}</div>{kind&&<><TextField id="shipment-event-occurred_on" label="تاریخ (شمسی)" calendar required ltr value={date} onChange={(e)=>setDate(e.target.value)} error={fieldErrors.occurred_on}/><TextField id="shipment-event-reference" label="مرجع" required value={reference} onChange={(e)=>setReference(e.target.value)} error={fieldErrors.reference}/><TextField id="shipment-event-evidence" label="مدرک" required value={evidence} onChange={(e)=>setEvidence(e.target.value)} error={fieldErrors.evidence}/>{kind==='receipt_linked'?<SelectField id="shipment-event-receipt_id" label="رسید ثبت‌شده" required value={receipt} placeholder="انتخاب" options={(receipts.data??[]).filter((row)=>row.status==='posted').map((row)=>({value:row.id,label:`${formatDate(row.document_date)} · ${row.warehouse_name}`}))} onChange={(e)=>setReceipt(e.target.value)} error={fieldErrors.receipt_id}/>:null}<FormMessage>{formError}</FormMessage><Button busy={busy} onClick={()=>void append()}>ثبت {eventLabels[kind]}</Button></>}</>:null}
  </div></Dialog>;
}
