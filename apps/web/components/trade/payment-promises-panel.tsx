'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { adjustmentApi } from '@/lib/api/settlement-adjustments';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso, tehranIsoToday } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';

export function PaymentPromisesPanel({invoiceId,currency}:{invoiceId:string;currency:string}){
  const {company:{company_id:id},can}=useCompany();
  const history=useResource(`payment-promises:${id}:${invoiceId}`,(signal)=>adjustmentApi.promises(id,invoiceId,signal));
  const [dialog,setDialog]=useState<'new'|'withdraw'|null>(null);
  const [date,setDate]=useState(journalDateInput),[amount,setAmount]=useState(''),[evidence,setEvidence]=useState('');
  const request=useTradeDraftRequestKey();
  const {busy,formError,fieldErrors,submit,reject,clearErrors}=useFormSubmit('payment-promise');
  const latest=history.data?.[0];
  function open(mode:'new'|'withdraw'){setDialog(mode);setDate(latest?.promised_on?journalDateInput(latest.promised_on):journalDateInput());setAmount(latest?.promised_amount?.replace(/\.0+$/, '') ?? '');setEvidence('');clearErrors();}
  async function save() {
    const promised_on = dialog === 'withdraw' ? null : journalDateToIso(date);
    const promised_amount = dialog === 'withdraw' ? null : amount.replace(/^0+(?=\d)/, '');
    const errors: Record<string, string> = {};
    if (dialog === 'new') {
      if (!promised_on || promised_on < tehranIsoToday()) errors.promised_on = 'تاریخ وعده باید امروز یا پس از آن باشد.';
      const valid = currency === 'IRR' ? /^\d{1,38}$/.test(amount) : /^\d{1,38}(?:\.\d{1,10})?$/.test(amount);
      if (!valid || !/[1-9]/.test(amount)) errors.promised_amount = currency === 'IRR'
        ? 'مبلغ مثبت ریالی بدون اعشار وارد کنید.' : 'مبلغ مثبت با حداکثر ۱۰ رقم اعشار وارد کنید.';
    }
    if (!evidence.trim()) errors.evidence = 'مدرک پیگیری را وارد کنید.';
    if (Object.keys(errors).length) return reject(errors);
    const body = { expected_version: latest?.version ?? 0, promised_on, promised_amount, evidence: evidence.trim() };
    const result = await submit(() => adjustmentApi.revisePromise(id, invoiceId, body, request(body)));
    if (result) { setDialog(null); history.reload(); }
  }
  return <Panel className="space-y-3" aria-label="پیگیری وصول"><div className="flex justify-between gap-2"><PanelTitle>پیگیری وصول</PanelTitle>{can('payment_promises','edit')&&!history.loading&&!history.error?<div className="flex gap-2"><Button variant="secondary" onClick={()=>open('new')}>ثبت وعده پرداخت</Button>{latest?.promised_on?<Button variant="ghost" onClick={()=>open('withdraw')}>لغو وعده</Button>:null}</div>:null}</div>
    {history.loading?<SkeletonRows/>:history.error?<ErrorState message={errorMessage(history.error)}/>:<Table caption="سوابق وعده‌های پرداخت" emptyContent={<EmptyState title="وعده پرداختی ثبت نشده است." />}><THead><tr><TH>تاریخ وعده</TH><TH>مبلغ</TH><TH>مدرک</TH><TH>نسخه</TH></tr></THead><tbody>{history.data?.length ? history.data.map((record)=><TR key={record.version}><TD>{record.promised_on?formatDate(record.promised_on):'لغو‌شده'}</TD><TD>{record.promised_amount===null?'—':record.currency_code==='IRR'?formatOrderAmount(record.promised_amount):`${formatOrderQuantity(record.promised_amount)} ${record.currency_code}`}</TD><TD>{record.evidence}</TD><TD>{record.version}</TD></TR>) : null}</tbody></Table>}
    <DialogPresence>{dialog?<Dialog open title={dialog==='withdraw'?'لغو وعده پرداخت':'وعده پرداخت جدید'} onClose={()=>{if(!busy)setDialog(null);}} headerActions={<Button busy={busy} onClick={()=>void save()}>ثبت</Button>}><div className="space-y-3">{dialog==='new'?<><TextField id="payment-promise-promised_on" label="تاریخ وعده (شمسی)" calendar required ltr value={date} onChange={(e)=>setDate(e.target.value)} error={fieldErrors.promised_on}/><AmountField id="payment-promise-promised_amount" label={`مبلغ (${currency === "IRR" ? "ریال" : currency})`} required value={amount} onValueChange={setAmount} error={fieldErrors.promised_amount}/></>:null}<TextField id="payment-promise-evidence" label="مدرک پیگیری" maxLength={500} required value={evidence} onChange={(e)=>setEvidence(e.target.value)} error={fieldErrors.evidence}/><FormMessage>{formError}</FormMessage></div></Dialog>:null}</DialogPresence>
  </Panel>;
}
