'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { inventoryOperationsApi, type LinkedPurchaseCost } from '@/lib/api/inventory-operations';
import { tradeDocumentsApi } from '@/lib/api/trade-documents';
import { tradeOrdersApi } from '@/lib/api/trade-orders';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';
import { InventoryPagination } from './inventory-pagination';

export function LinkedPurchaseCostPanel() {
  const {company:{company_id:id},can}=useCompany();
  const [page,setPage]=useState(0),[adding,setAdding]=useState(false),[selected,setSelected]=useState<LinkedPurchaseCost[]|null>(null);
  const visible=can('journals','view')&&can('purchasing','view');
  const records=useResource(visible?`linked-costs:${id}:${page}`:null,signal=>inventoryOperationsApi.linkedCosts(id,page*25,signal));
  const groups=new Map<string,LinkedPurchaseCost[]>();
  for(const row of records.data??[])groups.set(row.plan_digest,[...(groups.get(row.plan_digest)??[]),row]);
  const rows=Array.from(groups.values());
  function update(group:LinkedPurchaseCost[]){setAdding(false);setSelected(group);records.reload();}
  if(!visible)return null;
  return <Panel className="space-y-3">
    <div className="flex flex-wrap justify-between gap-2"><PanelTitle>اصلاح بهای خرید بین شعب</PanelTitle>{can('inventory','create')&&can('purchasing','create')&&can('journals','create')?<Button onClick={()=>setAdding(true)}>ثبت اصلاح بهای بین شعب</Button>:null}</div>
    {records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)}/>:<Table caption="اصلاحات بهای خرید با اسناد مرتبط" emptyContent={<EmptyState title="اصلاحی ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>تاریخ</TH><TH>مبلغ</TH><TH>وضعیت</TH><TH>عملیات</TH></tr></THead><tbody>{rows.length ? rows.slice(0,25).map(group=><TR key={group[0].plan_digest}><TD>{group[0].reference}</TD><TD>{formatDate(group[0].document_date)}</TD><TD>{formatOrderAmount(group[0].amount_irr)}</TD><TD>{group.every(row=>row.journal.status==='posted')?'ثبت قطعی':'پیش‌نویس'}</TD><TD><Button variant="ghost" onClick={()=>setSelected(group)}>بازبینی</Button></TD></TR>) : null}</tbody></Table>}
    <InventoryPagination page={page} count={rows.length} onPage={setPage}/>
    <DialogPresence>{adding?<LinkedCostEditor onClose={()=>setAdding(false)} onSaved={update}/>:null}</DialogPresence>
    <DialogPresence>{selected?<LinkedCostReview key={selected[0].plan_digest} rows={selected} onClose={()=>setSelected(null)} onUpdated={update}/>:null}</DialogPresence>
  </Panel>;
}

function LinkedCostEditor({onClose,onSaved}:{onClose:()=>void;onSaved:(rows:LinkedPurchaseCost[])=>void}) {
  const {company:{company_id:id}}=useCompany();
  const [order,setOrder]=useState(''),[line,setLine]=useState(''),[date,setDate]=useState(journalDateInput),[amount,setAmount]=useState(''),[direction,setDirection]=useState('increase'),[account,setAccount]=useState(''),[reference,setReference]=useState(''),[party,setParty]=useState('');
  const [returnedFreight,setReturnedFreight]=useState(false),[expense,setExpense]=useState(''),[claim,setClaim]=useState(''),[claimAccount,setClaimAccount]=useState(''),[claimParty,setClaimParty]=useState(''),[evidence,setEvidence]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('linked-cost');
  const requestKey=useTradeDraftRequestKey();
  const orders=useResource(`linked-cost-orders:${id}`,signal=>tradeOrdersApi.list(id,'purchase',100,0,signal));
  const receipts=useResource(order?`linked-cost-receipts:${id}:${order}`:null,signal=>tradeDocumentsApi.list({companyId:id,kind:'purchase',orderId:order,documentType:'movement'},100,0,signal));
  const parties=useResource(`linked-cost-parties:${id}`,signal=>masterApi.list(id,'counterparty',signal));
  const accounts=useResource(`linked-cost-accounts:${id}`,signal=>chartApi.accounts(id,{signal}));
  const roles=useResource(`linked-cost-roles:${id}`,signal=>chartApi.roles(id,{signal}));
  const choices=(receipts.data??[]).filter(row=>row.status==='posted').flatMap(row=>row.lines.map(entry=>({value:entry.id,label:`${entry.item_name} · ${formatDate(row.document_date)} · ${formatOrderQuantity(entry.quantity)} · ${row.id.slice(0,8)}/${entry.position}`})));
  async function save(){
    const iso=journalDateToIso(date);
    if(!line)return reject({receipt_line_id:'ردیف رسید را انتخاب کنید.'});
    if(!iso)return reject({document_date:'تاریخ را بررسی کنید.'});
    if(!/^[1-9][0-9]{0,23}$/.test(amount))return reject({amount_irr:'مبلغ ریالی صحیح و مثبت وارد کنید.'});
    if(!account)return reject({clearing_account_id:'حساب واسط را انتخاب کنید.'});
    if(!reference.trim())return reject({reference:'مرجع هزینه را وارد کنید.'});
    const body={receipt_line_id:line,document_date:iso,amount_irr:direction==='decrease'?`-${amount}`:amount,clearing_account_id:account,reference:reference.trim(),counterparty_id:party||null,...(returnedFreight?{returned_freight:true,returned_expense_account_id:expense||null,returned_claim_irr:claim||'0',returned_claim_account_id:claimAccount||null,returned_claim_counterparty_id:claimParty||null,returned_evidence:evidence.trim()}: {})};
    const result=await submit(()=>inventoryOperationsApi.prepareLinkedCost(id,{...body,correction_id:requestKey(body)}));
    if(result)onSaved(result);
  }
  return <Dialog open placement="end" title="ثبت اصلاح بهای بین شعب" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>آماده‌سازی اسناد</Button>}><div className="space-y-3">
    <SelectField id="linked-cost-order" label="سفارش خرید" required placeholder="انتخاب" value={order} options={(orders.data??[]).map(row=>({value:row.id,label:`${row.counterparty_name} · ${formatDate(row.order_date)} · ${row.id.slice(0,8)}`}))} onChange={event=>{setOrder(event.target.value);setLine('');}}/>
    <SelectField id="linked-cost-receipt_line_id" label="ردیف رسید ثبت‌شده" required placeholder="انتخاب" value={line} options={choices} onChange={event=>setLine(event.target.value)} error={fieldErrors.receipt_line_id}/>
    <TextField id="linked-cost-document_date" label="تاریخ اصلاح (شمسی)" calendar required ltr value={date} onChange={event=>setDate(event.target.value)} error={fieldErrors.document_date}/>
    <SelectField id="linked-cost-direction" label="نوع اصلاح" value={direction} options={[{value:'increase',label:'افزایش بها'},{value:'decrease',label:'کاهش بها'}]} onChange={event=>setDirection(event.target.value)}/>
    <AmountField id="linked-cost-amount_irr" label="مبلغ اصلاح (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr}/>
    <SelectField id="linked-cost-clearing_account_id" label="حساب واسط انتقال داخلی" required placeholder="انتخاب" value={account} options={(accounts.data??[]).filter(row=>row.is_active&&row.level==='subsidiary'&&row.normal_balance==='debit'&&row.code.startsWith('105')&&!row.detail1?.required&&!row.detail2?.required&&roles.data&&!roles.data.some(role=>role.account_id===row.id)).map(row=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={event=>setAccount(event.target.value)} error={fieldErrors.clearing_account_id}/>
    <SelectField id="linked-cost-counterparty_id" label="طرف حساب هزینه" value={party} options={[{value:'',label:'بدون طرف حساب'},...(parties.data??[]).filter(row=>row.is_active).map(row=>({value:row.id,label:row.name}))]} onChange={event=>setParty(event.target.value)} error={fieldErrors.counterparty_id}/>
    <TextField id="linked-cost-reference" label="مرجع هزینه یا اصلاح مستند" required maxLength={240} value={reference} onChange={event=>setReference(event.target.value)} error={fieldErrors.reference}/>
    <CheckboxField id="linked-cost-returned_freight" label="هزینه حمل مربوط به خریدی است که قبلاً بخشی از آن برگشت خورده" checked={returnedFreight} onChange={(event)=>setReturnedFreight(event.target.checked)} />
    {returnedFreight?<div className="space-y-3 rounded-control border border-border p-3">
      <SelectField id="linked-cost-returned_expense_account_id" label="حساب هزینه غیرقابل بازیافت" value={expense} options={[{value:'',label:'در صورت نیاز'},...(accounts.data??[]).filter(row=>row.is_active&&row.level==='subsidiary'&&row.normal_balance==='debit'&&/^[78]/.test(row.code)&&!row.detail1?.required&&!row.detail2?.required).map(row=>({value:row.id,label:`${row.code} · ${row.title}`}))]} onChange={event=>setExpense(event.target.value)} error={fieldErrors.returned_expense_account_id}/>
      <AmountField id="linked-cost-returned_claim_irr" label="مبلغ قابل مطالبه سهم برگشت (ریال)" value={claim} onValueChange={setClaim} error={fieldErrors.returned_claim_irr}/>
      {claim&&claim!=='0'?<><SelectField id="linked-cost-returned_claim_account_id" label="حساب طلب" required value={claimAccount} placeholder="انتخاب" options={(accounts.data??[]).filter(row=>row.is_active&&row.level==='subsidiary'&&row.normal_balance==='debit'&&row.code.startsWith('104')&&[row.detail1?.type,row.detail2?.type].includes('counterparty')).map(row=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={event=>setClaimAccount(event.target.value)} error={fieldErrors.returned_claim_account_id}/><SelectField id="linked-cost-returned_claim_counterparty_id" label="طرف حساب متعهد" required value={claimParty} placeholder="انتخاب" options={(parties.data??[]).filter(row=>row.is_active).map(row=>({value:row.id,label:row.name}))} onChange={event=>setClaimParty(event.target.value)} error={fieldErrors.returned_claim_counterparty_id}/></>:null}
      <TextField id="linked-cost-returned_evidence" label="مدرک بازیافت یا عدم بازیافت هزینه" value={evidence} maxLength={500} onChange={event=>setEvidence(event.target.value)} error={fieldErrors.returned_evidence}/>
    </div>:null}
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}

function LinkedCostReview({rows,onClose,onUpdated}:{rows:LinkedPurchaseCost[];onClose:()=>void;onUpdated:(rows:LinkedPurchaseCost[])=>void}) {
  const {company:{company_id:id},can}=useCompany();
  const branches=useResource(`linked-cost-branches:${id}`,signal=>accessApi.listBranches(id,{signal}));
  const {busy,formError,submit}=useFormSubmit('linked-cost-post');
  const complete=rows.length===rows[0].member_count;
  return <Dialog open placement="end" title={rows[0].reference} onClose={()=>{if(!busy)onClose();}}><div className="space-y-4">
    <p>{formatOrderAmount(rows[0].amount_irr)} · {formatDate(rows[0].document_date)}</p>
    {rows[0].returned_share_irr!=null?<p className="text-sm">سهم هزینه حمل کالای برگشتی {formatOrderAmount(rows[0].returned_share_irr)}</p>:null}
    {rows.map(row=><section key={row.journal.id} className="space-y-2"><PanelTitle>{branches.data?.find(branch=>branch.id===row.journal.branch_id)?.name??(row.journal.branch_id?'شعبه':'بدون شعبه')}</PanelTitle><JournalPostingReview journal={row.journal}/></section>)}
    {!complete?<FormMessage tone="warning">تمام اسناد مربوط به این اصلاح در دسترس نیستند.</FormMessage>:null}
    {complete&&rows.every(row=>row.journal.status==='draft')&&can('inventory','approve')&&can('purchasing','approve')&&can('journals','approve')&&can('journals','post')?<Button busy={busy} onClick={async()=>{const result=await submit(()=>inventoryOperationsApi.postLinkedCost(id,rows));if(result)onUpdated(result);}}>تأیید نسخه‌ها و ثبت قطعی همه اسناد</Button>:null}
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
