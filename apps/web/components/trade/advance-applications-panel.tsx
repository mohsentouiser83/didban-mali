'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, SkeletonRows, ErrorState } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { settlementsApi, type Settlement, type AdvanceApplication } from '@/lib/api/settlements';
import { stageTwoApi } from '@/lib/api/stage-two';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, parseOrderDecimal } from '@/lib/trade-orders';
import { LinkedCostJournalReviews } from './linked-cost-journal-reviews';
import { JournalPostingReview } from './journal-posting-review';

export function AdvanceApplicationsPanel({settlement,onUpdated}:{settlement:Settlement;onUpdated:(item:Settlement)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [date,setDate]=useState(journalDateInput),[invoice,setInvoice]=useState(''),[amount,setAmount]=useState(''),[evidence,setEvidence]=useState(''),[selected,setSelected]=useState<AdvanceApplication|null>(null);
  const history=useResource(`advance-appl:${id}:${settlement.id}`,(signal)=>settlementsApi.advances(id,settlement.direction,settlement.id,signal));
  const iso=journalDateToIso(date);
  const invoices=useResource(iso?`advance-invoices:${id}:${settlement.id}:${iso}`:null,(signal)=>stageTwoApi.openItems(id,settlement.direction,new URLSearchParams({as_of:iso!,counterparty_id:settlement.counterparty_id}),signal));
  const eligibleInvoices=(invoices.data??[]).filter((row)=>row.order_id===(settlement.purchase_order_id??settlement.sales_order_id)&&(row.currency_code??'IRR')===(settlement.currency_code??'IRR'));
  const key=useTradeDraftRequestKey();const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('advance-application');
  async function prepare(){const value=parseOrderDecimal(amount);if(!invoice||!iso||!value||value==='0'||!evidence.trim())return reject({amount_irr:'تاریخ، فاکتور، مبلغ و مدرک را بررسی کنید.'});const body={invoice_id:invoice,document_date:iso,amount_irr:value,evidence:evidence.trim()};const result=await submit(()=>settlementsApi.applyAdvance(id,settlement.direction,settlement.id,body,key(body)));if(result){setSelected(result);history.reload();}}
  const canPrepare = Number(settlement.remaining_advance_irr??0)>0 && can('settlements','create');
  return <section className="space-y-3 rounded-control border border-border p-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-medium">اعمال پیش‌پرداخت یا پیش‌دریافت</h3>
      {canPrepare && <Button busy={busy} onClick={()=>void prepare()}>آماده‌سازی سند اعمال</Button>}
    </div>
    <p>مانده پیش‌پرداخت/پیش‌دریافت {settlement.remaining_advance_irr===undefined||settlement.remaining_advance_irr===null?'نامشخص':formatOrderAmount(settlement.remaining_advance_irr)}</p>
    {history.loading?<SkeletonRows/>:history.error?<ErrorState message={errorMessage(history.error)}/>:<Table caption="سوابق اعمال پیش‌دریافت و پیش‌پرداخت" emptyContent={<EmptyState title="پیش‌پرداخت یا پیش‌دریافتی اعمال نشده است." />}><THead><tr><TH>تاریخ</TH><TH>مبلغ</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{history.data?.map((row)=><TR key={row.id}><TD>{formatDate(row.document_date)}</TD><TD>{formatOrderAmount(row.amount_irr)}</TD><TD>{row.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${formatDate(row.document_date)}`} actions={[{ id: 'review', label: "بازبینی", onSelect: ()=>setSelected(row) }]}/></TD></TR>)}</tbody></Table>}
    {canPrepare?<><TextField id="advance-application-document_date" label="تاریخ اعمال (شمسی)" calendar required ltr value={date} onChange={(e)=>{setDate(e.target.value);setInvoice('');}} error={fieldErrors.document_date}/><SelectField id="advance-application-invoice_id" label="فاکتور مقصد" required value={invoice} placeholder="انتخاب" options={eligibleInvoices.map((row)=>({value:row.invoice_id,label:`${row.invoice_reference} · ${formatOrderAmount(row.open_irr)}`}))} onChange={(e)=>setInvoice(e.target.value)} error={fieldErrors.invoice_id}/><AmountField id="advance-application-amount_irr" label="مبلغ اعمال (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr}/><TextField id="advance-application-evidence" label="مدرک اعمال" required value={evidence} onChange={(e)=>setEvidence(e.target.value)} error={fieldErrors.evidence}/></>:null}
    {selected?<><JournalPostingReview journal={selected.journal}/>{selected.linked_cost_journals?.length?<LinkedCostJournalReviews rows={selected.linked_cost_journals}/>:null}{selected.journal.status==='draft'&&can('settlements','approve')&&can('journals','approve')&&can('journals','post')?<Button busy={busy} onClick={async()=>{const result=await submit(()=>settlementsApi.postAdvance(id,settlement.direction,settlement.id,selected));if(result){setSelected(result);history.reload();invoices.reload();setInvoice('');setAmount('');setEvidence('');const fresh=await submit(()=>settlementsApi.get(id,settlement.direction,settlement.id));if(fresh)onUpdated(fresh);}}}>تأیید نسخه و ثبت قطعی اعمال</Button>:null}</>:null}
    {invoices.error?<ErrorState message={errorMessage(invoices.error)}/>:null}
    <FormMessage>{formError}</FormMessage>
  </section>;
}
