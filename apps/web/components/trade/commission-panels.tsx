'use client';

import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { commissionApi, type CommissionTerm } from '@/lib/api/commissions';
import { chartApi } from '@/lib/api/chart';
import { masterApi } from '@/lib/api/master-data';
import type { Contract } from '@/lib/api/commercial';
import type { Journal } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, parseOrderDecimal } from '@/lib/trade-orders';
import { JournalPostingReview } from './journal-posting-review';

export function CommissionTermDialog({contract,onClose}:{contract:Contract;onClose:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [payee,setPayee]=useState(''),[account,setAccount]=useState(''),[rate,setRate]=useState(''),[evidence,setEvidence]=useState('');
  const [result,setResult]=useState<CommissionTerm|null>(null);
  const parties=useResource(`commission-parties:${id}`,(signal)=>masterApi.list(id,'counterparty',signal));
  const accounts=useResource(`commission-accounts:${id}`,(signal)=>chartApi.accounts(id,{signal}));
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('commission-term');
  async function save(){const rate_percent=parseOrderDecimal(rate);if(!payee||!account||!rate_percent||Number(rate_percent)<=0||Number(rate_percent)>100||!evidence.trim())return reject({rate_percent:'اطلاعات و نرخ درصد را بررسی کنید.'});const row=await submit(()=>commissionApi.setTerm(id,contract.id,{contract_version:contract.version,payee_id:payee,liability_account_id:account,rate_percent,evidence:evidence.trim()}));if(row)setResult(row);}
  return <Dialog open title="تأیید شرایط پورسانت" onClose={()=>{if(!busy)onClose();}} footer={result?<Button onClick={onClose}>بستن</Button>:<Button busy={busy} onClick={()=>void save()}>تأیید شرایط</Button>}><div className="space-y-3"><p>قرارداد {contract.contract_kind} · نسخه {contract.version}</p>{result?<p role="status">شرایط پورسانت تأیید شد. نرخ {result.rate_percent}٪</p>:<><SelectField id="commission-term-payee_id" label="ذینفع" required value={payee} placeholder="انتخاب" options={(parties.data??[]).filter((row)=>row.is_active).map((row)=>({value:row.id,label:row.name}))} onChange={(e)=>setPayee(e.target.value)} error={fieldErrors.payee_id}/><SelectField id="commission-term-liability_account_id" label="حساب بدهی پورسانت" required value={account} placeholder="انتخاب" options={(accounts.data??[]).filter((row)=>row.is_active&&row.level==='subsidiary'&&row.normal_balance==='credit').map((row)=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={(e)=>setAccount(e.target.value)} error={fieldErrors.liability_account_id}/><TextField id="commission-term-rate_percent" label="نرخ پورسانت (درصد)" required value={rate} onChange={(e)=>setRate(e.target.value)} error={fieldErrors.rate_percent}/><TextField id="commission-term-evidence" label="مستند قرارداد" required value={evidence} onChange={(e)=>setEvidence(e.target.value)} error={fieldErrors.evidence}/><FormMessage>{formError}</FormMessage></>}</div></Dialog>;
}
export function InvoiceCommissionPanel({orderId,invoiceId}:{orderId:string;invoiceId:string}){
  const {company:{company_id:id},can}=useCompany();
  const [date,setDate]=useState(journalDateInput),[asOf,setAsOf]=useState<string|null>(null),[draft,setDraft]=useState<Journal|null>(null);
  const preview=useResource(asOf?`commission-preview:${id}:${orderId}:${invoiceId}:${asOf}`:null,(signal)=>commissionApi.preview(id,orderId,invoiceId,asOf!,signal));
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('commission');
  return <Panel className="space-y-3" aria-label="پورسانت فروش"><PanelTitle>پورسانت فروش</PanelTitle><div className="flex flex-wrap gap-3 items-end"><TextField id="commission-as_of" label="تاریخ مبنا (شمسی)" calendar value={date} onChange={(e)=>{setDate(e.target.value);setAsOf(null);setDraft(null);}} error={fieldErrors.as_of}/><Button variant="secondary" onClick={()=>{const iso=journalDateToIso(date);if(!iso)return reject({as_of:'تاریخ معتبر وارد کنید.'});setAsOf(iso);preview.reload();}}>محاسبه پورسانت</Button></div>
    {preview.loading?<SkeletonRows/>:preview.error?<ErrorState message={errorMessage(preview.error)}/>:preview.data?<><dl className="grid gap-3 sm:grid-cols-3"><div><dt>خالص فروش واجد شرایط</dt><dd>{formatOrderAmount(preview.data.net_irr)}</dd></div><div><dt>پورسانت محاسبه‌شده</dt><dd>{formatOrderAmount(preview.data.accrued_irr)}</dd></div><div><dt>تغییر قابل ثبت</dt><dd>{formatOrderAmount(preview.data.change_irr)}</dd></div></dl><p>{preview.data.terms_evidence}</p>{preview.data.prior_journals.map((journal)=><ButtonLink key={journal} href={`/companies/${id}/journals/${journal}`}>سند پیشین</ButtonLink>)}{can('sales_commissions', 'create')&&Number(preview.data.change_irr)!==0&&!draft?<Button busy={busy} onClick={async()=>{const result=await submit(()=>commissionApi.prepare(id,orderId,invoiceId,preview.data!));if(result)setDraft(result);}}>آماده‌سازی سند پورسانت</Button>:null}</>:null}
    {draft?<><JournalPostingReview journal={draft}/>{draft.status==='draft'&&can('sales_commissions', 'approve')&&can('journals','approve')&&can('journals','post')?<Button busy={busy} onClick={async()=>{const result=await submit(()=>commissionApi.post(id,orderId,invoiceId,draft));if(result){setDraft(result);preview.reload();}}}>تأیید نسخه و ثبت قطعی پورسانت</Button>:null}</>:null}<FormMessage>{formError}</FormMessage>
  </Panel>;
}
