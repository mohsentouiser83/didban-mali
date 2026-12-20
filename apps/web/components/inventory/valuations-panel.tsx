'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { inventoryReviewApi, type Valuation, type ValuationInput } from '@/lib/api/inventory-review';
import { masterApi, type MasterRecord } from '@/lib/api/master-data';
import type { Journal } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, parseOrderDecimal } from '@/lib/trade-orders';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { InventoryPagination } from './inventory-pagination';

const labels={write_down:'کاهش ارزش',reversal:'برگشت کاهش ارزش'};
export function ValuationsPanel(){
  const {company:{company_id:id},can}=useCompany();
  const [page,setPage]=useState(0);
  const [adding,setAdding]=useState(false);
  const [selected,setSelected]=useState<Valuation|null>(null);
  const records=useResource(`valuations:${id}:${page}`,(signal)=>inventoryReviewApi.valuations(id,page*25,signal));
  const items=useResource(can('items','view')?`valuation-items:${id}`:null,(signal)=>masterApi.list(id,'item',signal));
  const warehouses=useResource(can('warehouses','view')?`valuation-warehouses:${id}`:null,(signal)=>masterApi.list(id,'warehouse',signal));
  return <Panel className="space-y-3"><div className="flex justify-between gap-2"><PanelTitle>کاهش ارزش موجودی</PanelTitle>{can('inventory','create')&&can('items','view')?<Button onClick={()=>setAdding(true)}>ثبت تعدیل ارزش</Button>:null}</div>
    {records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)}/>:<Table caption="سوابق کاهش ارزش" emptyContent={<EmptyState title="تعدیل ارزشی ثبت نشده است." />}><THead><tr><TH>کالا</TH><TH>نوع</TH><TH>تاریخ</TH><TH>مبلغ</TH><TH>وضعیت</TH><TH>عملیات</TH></tr></THead><tbody>{records.data?.length ? records.data.slice(0,25).map((row)=><TR key={row.id}><TD>{items.data?.find((item)=>item.id===row.item_id)?.name??row.item_id}</TD><TD>{labels[row.action_kind]}</TD><TD>{formatDate(row.as_of)}</TD><TD>{formatOrderAmount(row.amount_irr)}</TD><TD>{row.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</TD><TD><Button variant="ghost" onClick={()=>setSelected(row)}>بازبینی</Button></TD></TR>) : null}</tbody></Table>}
    <InventoryPagination page={page} count={records.data?.length??0} onPage={setPage}/>
    <DialogPresence>{adding?<ValuationEditor items={items.data??[]} warehouses={warehouses.data??[]} onClose={()=>setAdding(false)} onSaved={(row)=>{setAdding(false);setSelected(row);records.reload();}}/>:null}</DialogPresence>
    <DialogPresence>{selected?<ValuationReview key={selected.id} record={selected} onClose={()=>setSelected(null)} onUpdated={()=>{records.reload();}}/>:null}</DialogPresence>
  </Panel>;
}
function ValuationEditor({items,warehouses,onClose,onSaved}:{items:MasterRecord[];warehouses:MasterRecord[];onClose:()=>void;onSaved:(row:Valuation)=>void}){
  const {company:{company_id:id},access}=useCompany();
  const [item,setItem]=useState(''),[warehouse,setWarehouse]=useState(''),[kind,setKind]=useState<ValuationInput['action_kind']>('write_down'),[date,setDate]=useState(journalDateInput),[amount,setAmount]=useState(''),[nrv,setNrv]=useState(''),[evidence,setEvidence]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('valuation');
  async function save(){
    const as_of=journalDateToIso(date),value=parseOrderDecimal(amount),net=parseOrderDecimal(nrv);
    if(!item||!as_of||!value||value==='0'||net===null||!evidence.trim()||(access?.branch_scope!=='all'&&!warehouse))return reject({evidence:'اطلاعات و مدرک ارزش بازیافتنی را کامل کنید.'});
    const row=await submit(()=>inventoryReviewApi.createValuation(id,{item_id:item,warehouse_id:warehouse||null,action_kind:kind,as_of,amount_irr:value,net_realizable_value_irr:net,evidence:{description:evidence.trim()}}));
    if(row)onSaved(row);
  }
  return <Dialog open placement="end" title="تعدیل ارزش موجودی" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت پیش‌نویس</Button>}><div className="space-y-3">
    <SelectField id="valuation-item_id" label="کالا" required value={item} placeholder="انتخاب" options={items.filter((row)=>row.is_active).map((row)=>({value:row.id,label:row.name}))} onChange={(e)=>setItem(e.target.value)} error={fieldErrors.item_id}/>
    <SelectField id="valuation-warehouse_id" label="انبار" value={warehouse} required={access?.branch_scope!=='all'} options={[{value:'',label:'کل شرکت'},...warehouses.filter((row)=>row.is_active).map((row)=>({value:row.id,label:row.name}))]} onChange={(e)=>setWarehouse(e.target.value)} error={fieldErrors.warehouse_id}/>
    <SelectField id="valuation-action_kind" label="نوع تعدیل" value={kind} options={Object.entries(labels).map(([value,label])=>({value,label}))} onChange={(e)=>setKind(e.target.value as ValuationInput['action_kind'])}/>
    <TextField id="valuation-as_of" label="تاریخ ارزیابی (شمسی)" calendar required ltr value={date} onChange={(e)=>setDate(e.target.value)} error={fieldErrors.as_of}/>
    <AmountField id="valuation-amount_irr" label="مبلغ تعدیل (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr}/>
    <AmountField id="valuation-net_realizable_value_irr" label="خالص ارزش بازیافتنی (ریال)" required value={nrv} onValueChange={setNrv} error={fieldErrors.net_realizable_value_irr}/>
    <TextField id="valuation-evidence" label="مستند ارزش بازیافتنی" required value={evidence} onChange={(e)=>setEvidence(e.target.value)} error={fieldErrors.evidence}/><FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
function ValuationReview({record,onClose,onUpdated}:{record:Valuation;onClose:()=>void;onUpdated:()=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [draft,setDraft]=useState<Journal|null>(null);
  const saved=useResource(record.journal_id?`valuation-review:${id}:${record.id}`:null,(signal)=>inventoryReviewApi.valuation(id,record.id,signal));
  const {busy,formError,submit}=useFormSubmit('valuation-review');
  const journal=draft??saved.data?.journal;
  return <Dialog open placement="end" title={labels[record.action_kind]} onClose={()=>{if(!busy)onClose();}}><div className="space-y-4"><p>{formatDate(record.as_of)} · {formatOrderAmount(record.amount_irr)}</p><p>خالص ارزش بازیافتنی {formatOrderAmount(record.net_realizable_value_irr)}</p>
    {saved.loading?<SkeletonRows/>:saved.error?<FormMessage>{errorMessage(saved.error)}</FormMessage>:null}
    {record.status!=='posted'&&journal?.status!=='posted'&&can('inventory','create')?<Button busy={busy} variant="secondary" onClick={async()=>{const result=await submit(()=>inventoryReviewApi.prepareValuation(id,record));if(result){setDraft(result.journal);onUpdated();}}}>آماده‌سازی سند</Button>:null}
    {journal?<><JournalPostingReview journal={journal}/>{journal.status==='draft'&&can('inventory','approve')&&can('journals','approve')&&can('journals','post')?<Button busy={busy} onClick={async()=>{const result=await submit(()=>inventoryReviewApi.postValuation(id,record,journal));if(result){setDraft(result.journal);onUpdated();}}}>تأیید نسخه و ثبت قطعی</Button>:null}</>:null}
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
