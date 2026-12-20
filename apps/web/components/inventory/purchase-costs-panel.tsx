'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { purchaseOperationsApi, type CostBasis, type PurchaseCost } from '@/lib/api/purchase-operations';
import { masterApi } from '@/lib/api/master-data';
import { accessApi } from '@/lib/api/access';
import { tradeOrdersApi } from '@/lib/api/trade-orders';
import { tradeDocumentsApi } from '@/lib/api/trade-documents';
import { journalsApi } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { InventoryPagination } from './inventory-pagination';

const bases:Record<CostBasis,string>={value:'ارزش',quantity:'مقدار',weight:'وزن'};
export function PurchaseCostsPanel(){
  const {company:{company_id:id},can}=useCompany();
  const [page,setPage]=useState(0),[adding,setAdding]=useState(false),[selected,setSelected]=useState<PurchaseCost|null>(null);
  const records=useResource(`purchase-costs:${id}:${page}`,(signal)=>purchaseOperationsApi.listCosts(id,page*25,signal));
  return <Panel className="space-y-3"><div className="flex justify-between gap-2"><PanelTitle>هزینه‌های خرید و حمل</PanelTitle>{can('inventory','create')?<Button onClick={()=>setAdding(true)}>ثبت هزینه</Button>:null}</div>
    {records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)}/>:<Table caption="هزینه‌های خرید" emptyContent={<EmptyState title="هزینه‌ای ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>تاریخ</TH><TH>مبلغ</TH><TH>مبنای تخصیص</TH><TH>وضعیت</TH><TH>عملیات</TH></tr></THead><tbody>{records.data?.length ? records.data.slice(0,25).map((row)=><TR key={row.id}><TD>{row.reference}</TD><TD>{formatDate(row.cost_date)}</TD><TD>{formatOrderAmount(row.amount_irr)}</TD><TD>{bases[row.basis]}</TD><TD>{row.status==='posted'?'ثبت قطعی':row.status==='draft'?'پیش‌نویس سند':'آماده‌نشده'}</TD><TD><Button variant="ghost" onClick={()=>setSelected(row)}>بازبینی</Button></TD></TR>) : null}</tbody></Table>}
    <InventoryPagination page={page} count={records.data?.length??0} onPage={setPage}/>
    <DialogPresence>{adding?<CostEditor onClose={()=>setAdding(false)} onSaved={(row)=>{setAdding(false);setSelected(row);records.reload();}}/>:null}</DialogPresence>
    <DialogPresence>{selected?<CostReview key={selected.id} record={selected} onClose={()=>setSelected(null)} onUpdated={(row)=>{setSelected(row);records.reload();}}/>:null}</DialogPresence>
  </Panel>;
}
function CostEditor({onClose,onSaved}:{onClose:()=>void;onSaved:(row:PurchaseCost)=>void}){
  const {company:{company_id:id},can,access}=useCompany();
  const [date,setDate]=useState(journalDateInput),[branch,setBranch]=useState(''),[party,setParty]=useState(''),[basis,setBasis]=useState<CostBasis>('value'),[amount,setAmount]=useState(''),[reference,setReference]=useState('');
  const parties=useResource(can('counterparties','view')?`cost-parties:${id}`:null,(signal)=>masterApi.list(id,'counterparty',signal));
  const branches=useResource(can('branches','view')?`cost-branches:${id}`:null,(signal)=>accessApi.listBranches(id,{signal}));
  const key=useTradeDraftRequestKey();const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('purchase-cost');
  async function save(){const cost_date=journalDateToIso(date),value=parseOrderDecimal(amount);if(!cost_date||!value||value==='0'||!reference.trim()||(access?.branch_scope==='selected'&&!branch))return reject({reference:'تاریخ، مبلغ، شعبه و مرجع را بررسی کنید.'});const body={cost_date,branch_id:branch||null,counterparty_id:party||null,basis,amount_irr:value,reference:reference.trim()};const result=await submit(()=>purchaseOperationsApi.createCost(id,body,key(body)));if(result)onSaved(result);}
  return <Dialog open title="ثبت هزینه خرید" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت هزینه</Button>}><div className="space-y-3"><TextField id="purchase-cost-cost_date" label="تاریخ (شمسی)" calendar required ltr value={date} onChange={(e)=>setDate(e.target.value)} error={fieldErrors.cost_date}/><TextField id="purchase-cost-reference" label="مرجع هزینه" required value={reference} onChange={(e)=>setReference(e.target.value)} error={fieldErrors.reference}/><AmountField id="purchase-cost-amount_irr" label="مبلغ (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr}/><SelectField id="purchase-cost-basis" label="مبنای تخصیص" value={basis} options={Object.entries(bases).map(([value,label])=>({value,label}))} onChange={(e)=>setBasis(e.target.value as CostBasis)}/><SelectField id="purchase-cost-branch_id" label="شعبه" value={branch} options={[{value:'',label:'بدون شعبه'},...(branches.data??[]).filter((row)=>row.is_active&&(access?.branch_scope==='all'||access?.branch_ids.includes(row.id))).map((row)=>({value:row.id,label:row.name}))]} onChange={(e)=>setBranch(e.target.value)} error={fieldErrors.branch_id}/><SelectField id="purchase-cost-counterparty_id" label="طرف حساب هزینه" value={party} options={[{value:'',label:'بدون طرف حساب'},...(parties.data??[]).filter((row)=>row.is_active).map((row)=>({value:row.id,label:row.name}))]} onChange={(e)=>setParty(e.target.value)} error={fieldErrors.counterparty_id}/><FormMessage>{formError}</FormMessage></div></Dialog>;
}
function CostReview({record,onClose,onUpdated}:{record:PurchaseCost;onClose:()=>void;onUpdated:(row:PurchaseCost)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [order,setOrder]=useState(''),[evidence,setEvidence]=useState(record.evidence??''),[line,setLine]=useState(''),[selected,setSelected]=useState<Record<string,string>>(Object.fromEntries(record.lines.map((value)=>[value.receipt_line_id,value.receipt_line_id]))),[dirty,setDirty]=useState(false);
  const orders=useResource(can('purchasing','view')?`cost-orders:${id}`:null,(signal)=>tradeOrdersApi.list(id,'purchase',100,0,signal));
  const receipts=useResource(order?`cost-receipts:${id}:${order}`:null,(signal)=>tradeDocumentsApi.list({companyId:id,kind:'purchase',orderId:order,documentType:'movement'},100,0,signal));
  const journal=useResource(record.journal_id?`purchase-cost-journal:${id}:${record.journal_id}:${record.version}`:null,(signal)=>journalsApi.get(id,record.journal_id!,signal));
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('purchase-cost-review');
  const choices=(receipts.data??[]).filter((row)=>row.status==='posted'&&row.branch_id===record.branch_id).flatMap((receipt)=>receipt.lines.map((entry)=>({value:entry.id,label:`${entry.item_name} · ${formatDate(receipt.document_date)} · ${formatOrderQuantity(entry.quantity)} · ${receipt.id.slice(0,8)}/${entry.position}`})));
  async function prepare(){if(!evidence.trim()||!Object.keys(selected).length)return reject({evidence:'مدرک و ردیف‌های رسید را انتخاب کنید.'});const result=await submit(()=>purchaseOperationsApi.prepareCost(id,record,evidence.trim(),Object.keys(selected)));if(result){setDirty(false);onUpdated(result);}}
  return <Dialog open placement="end" title={record.reference} onClose={()=>{if(!busy)onClose();}}><div className="space-y-3"><p>{formatOrderAmount(record.amount_irr)} · تخصیص بر اساس {bases[record.basis]}</p>
    {record.status!=='posted'&&can('inventory','create')?<><SelectField id="purchase-cost-review-order" label="سفارش خرید" value={order} placeholder="انتخاب" options={(orders.data??[]).map((row)=>({value:row.id,label:`${row.counterparty_name} · ${formatDate(row.order_date)} · ${formatOrderAmount(row.subtotal_irr)} · ${row.id.slice(0,8)}`}))} onChange={(e)=>{setOrder(e.target.value);setLine('');}}/><SelectField id="purchase-cost-review-line" label="ردیف رسید ثبت‌شده" value={line} placeholder="انتخاب" options={choices.filter((choice)=>!selected[choice.value])} onChange={(e)=>setLine(e.target.value)}/><Button variant="secondary" disabled={!line} onClick={()=>{setSelected({...selected,[line]:choices.find((choice)=>choice.value===line)?.label??line});setLine('');setDirty(true);}}>افزودن ردیف</Button><ul>{Object.entries(selected).map(([key,label])=><li className="flex justify-between items-center gap-2" key={key}><span className="wrap-anywhere">{label}</span><Button variant="ghost" onClick={()=>{setSelected((current)=>Object.fromEntries(Object.entries(current).filter(([id])=>id!==key)));setDirty(true);}}>حذف</Button></li>)}</ul><TextField id="purchase-cost-review-evidence" label="مدرک هزینه" required value={evidence} onChange={(e)=>{setEvidence(e.target.value);setDirty(true);}} error={fieldErrors.evidence}/><Button busy={busy} variant="secondary" onClick={()=>void prepare()}>آماده‌سازی تخصیص</Button></>:null}
    {record.lines.length?<Table caption="تخصیص هزینه و آثار بهای تمام‌شده"><THead><tr><TH>تخصیص</TH><TH>سهم موجودی</TH><TH>سهم کالای مصرف‌شده</TH></tr></THead><tbody>{record.lines.map((row)=><TR key={row.receipt_line_id}><TD>{formatOrderAmount(row.allocated_irr)}</TD><TD>{formatOrderAmount(row.remaining_share_irr)}</TD><TD>{formatOrderAmount(row.consumed_share_irr)}</TD></TR>)}</tbody></Table>:null}
    {journal.data?<JournalPostingReview journal={journal.data}/>:record.journal_id?<ButtonLink href={`/companies/${id}/journals/${record.journal_id}`}>مشاهدهٔ سند</ButtonLink>:null}
    {record.status==='draft'&&can('inventory','approve')&&can('journals','approve')&&can('journals','post')?<Button busy={busy} disabled={dirty||journal.loading||!journal.data} onClick={async()=>{const result=await submit(()=>purchaseOperationsApi.postCost(id,record));if(result)onUpdated(result);}}>تأیید نسخه و ثبت قطعی</Button>:null}
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
