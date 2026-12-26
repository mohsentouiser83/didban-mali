'use client';

import { useState } from 'react';
import { DetailFields } from '@/components/ui/detail';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { chartApi } from '@/lib/api/chart';
import { inventoryOperationsApi, type PromotionalIssue } from '@/lib/api/inventory-operations';
import { masterApi, warehouseLabel } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';
import { InventoryPagination } from './inventory-pagination';

export function PromotionalIssuesPanel() {
  const {company:{company_id:id},can}=useCompany();
  const [page,setPage]=useState(0);
  const [adding,setAdding]=useState(false);
  const [selected,setSelected]=useState<PromotionalIssue|null>(null);
  const records=useResource(can('journals','view')?`promotional-issues:${id}:${page}`:null,(signal)=>inventoryOperationsApi.promotionalIssues(id,page*25,signal));
  const update=(record:PromotionalIssue)=>{setAdding(false);setSelected(record);records.reload();};
  return <Panel className="space-y-3">
    <div className="flex flex-wrap justify-between gap-2"><PanelTitle>خروج کالای تبلیغاتی مستقل</PanelTitle>{can('inventory','create')&&can('journals','create')&&can('warehouses','view')&&can('items','view')&&can('chart_of_accounts','view')?<Button onClick={()=>setAdding(true)}>ثبت خروج تبلیغاتی</Button>:null}</div>
    {!can('journals','view')?<p className="text-sm text-muted">مشاهدهٔ سند حسابداری برای بررسی خروج تبلیغاتی لازم است.</p>:records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)}/>:<Table caption="سوابق خروج تبلیغاتی" emptyContent={<EmptyState title="خروج تبلیغاتی ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>تاریخ</TH><TH>مقدار</TH><TH>ارزش</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{records.data?.length ? records.data.slice(0,25).map((row)=><TR key={row.journal.id} detail={() => setSelected(row)}><TD>{row.reference}</TD><TD>{formatDate(row.document_date)}</TD><TD>{formatOrderQuantity(row.quantity)}</TD><TD>{formatOrderAmount(row.value_irr)}</TD><TD><Badge tone={row.journal.status==='posted'?'success':'neutral'}>{row.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</Badge></TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.reference}`} actions={[{ id: 'review', label: "بازبینی", onSelect: ()=>setSelected(row) }]}/></TD></TR>) : null}</tbody></Table>}
    <InventoryPagination page={page} count={records.data?.length??0} onPage={setPage}/>
    <DialogPresence>{adding?<IssueEditor onClose={()=>setAdding(false)} onSaved={update}/>:null}</DialogPresence>
    <DialogPresence>{selected?<IssueReview key={selected.journal.id} record={selected} onClose={()=>setSelected(null)} onUpdated={update}/>:null}</DialogPresence>
  </Panel>;
}

function IssueEditor({onClose,onSaved}:{onClose:()=>void;onSaved:(record:PromotionalIssue)=>void}) {
  const {company:{company_id:id}}=useCompany();
  const [warehouse,setWarehouse]=useState(''),[item,setItem]=useState(''),[lot,setLot]=useState('');
  const [date,setDate]=useState(journalDateInput),[quantity,setQuantity]=useState(''),[reference,setReference]=useState(''),[account,setAccount]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('promotion');
  const requestKey=useTradeDraftRequestKey();
  const warehouses=useResource(`promotion-warehouses:${id}`,(signal)=>masterApi.list(id,'warehouse',signal));
  const items=useResource(`promotion-items:${id}`,(signal)=>masterApi.stockItems(id, signal));
  const accounts=useResource(`promotion-accounts:${id}`,(signal)=>chartApi.accounts(id,{signal}));
  const roles=useResource(`promotion-roles:${id}`,(signal)=>chartApi.roles(id,{signal}));
  const lots=useResource(item?`promotion-lots:${id}:${item}`:null,(signal)=>inventoryOperationsApi.lots(id,item,signal));
  async function save(){
    const iso=journalDateToIso(date),qty=parseOrderDecimal(quantity);
    if(!warehouse||!item||!iso||!qty||qty==='0'||!account||!reference.trim())return reject({reference:'اطلاعات خروج و حساب هزینه را کامل کنید.'});
    const body={warehouse_id:warehouse,item_id:item,lot_id:lot||null,document_date:iso,quantity:qty,expense_account_id:account,reference:reference.trim()};
    const result=await submit(()=>inventoryOperationsApi.preparePromotionalIssue(id,{...body,issue_id:requestKey(body)}));
    if(result)onSaved(result);
  }
  return <Dialog open placement="end" title="ثبت خروج کالای تبلیغاتی" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>آماده‌سازی سند</Button>}><div className="space-y-3">
    <SelectField id="promotion-warehouse_id" label="انبار" required placeholder="انتخاب" value={warehouse} options={(warehouses.data??[]).filter(row=>row.is_active).map(row=>({value:row.id,label:warehouseLabel(warehouses.data??[],row.id)}))} onChange={e=>setWarehouse(e.target.value)} error={fieldErrors.warehouse_id}/>
    <SelectField id="promotion-item_id" label="کالا" required placeholder="انتخاب" value={item} options={(items.data??[]).filter(row=>row.is_active).map(row=>({value:row.id,label:row.name}))} onChange={e=>{setItem(e.target.value);setLot('');}} error={fieldErrors.item_id}/>
    {lots.data?.length?<SelectField id="promotion-lot_id" label="سری / بچ" value={lot} options={[{value:'',label:'بدون سری'},...lots.data.map(row=>({value:row.id,label:row.lot_code}))]} onChange={e=>setLot(e.target.value)} error={fieldErrors.lot_id}/>:null}
    <TextField id="promotion-quantity" label="مقدار خروج" required ltr value={quantity} onChange={e=>setQuantity(e.target.value)} error={fieldErrors.quantity}/>
    <TextField id="promotion-document_date" label="تاریخ خروج (شمسی)" calendar required ltr value={date} onChange={e=>setDate(e.target.value)} error={fieldErrors.document_date}/>
    <TextField id="promotion-reference" label="مرجع و مدرک تبلیغات" required value={reference} onChange={e=>setReference(e.target.value)} error={fieldErrors.reference}/>
    <SelectField id="promotion-expense_account_id" label="حساب هزینه تبلیغات" required placeholder="انتخاب" value={account} options={(accounts.data??[]).filter(row=>row.is_active&&row.level==='subsidiary'&&row.normal_balance==='debit'&&row.code.startsWith('801')&&!row.detail1?.required&&!row.detail2?.required&&roles.data&&!roles.data.some(role=>role.account_id===row.id)).map(row=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={e=>setAccount(e.target.value)} error={fieldErrors.expense_account_id}/>
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}

function IssueReview({record,onClose,onUpdated}:{record:PromotionalIssue;onClose:()=>void;onUpdated:(record:PromotionalIssue)=>void}) {
  const {company:{company_id:id},can}=useCompany();
  const {busy,formError,submit}=useFormSubmit('promotion-post');
  return <Dialog open placement="end" title={record.reference} onClose={()=>{if(!busy)onClose();}}><div className="space-y-4">
    <DetailFields fields={[
      ['تاریخ سند', formatDate(record.document_date), 'date'],
      ['مقدار', formatOrderQuantity(record.quantity), 'group'],
      ['ارزش', formatOrderAmount(record.value_irr), 'amount'],
    ]} />
    <JournalPostingReview journal={record.journal}/>
    {record.journal.status==='draft'&&can('inventory','approve')&&can('journals','approve')&&can('journals','post')?<Button busy={busy} onClick={async()=>{const posted=await submit(()=>inventoryOperationsApi.postPromotionalIssue(id,record));if(posted)onUpdated(posted);}}>تأیید نسخه و ثبت قطعی خروج</Button>:null}
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
