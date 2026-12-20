'use client';
import { ChoiceField } from '@/components/ui/choice-field';
import { useState,useRef } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { AmountField } from '@/components/ui/amount-field';
import { FormMessage,TextField,TextAreaField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { journalDateInput,journalDateToIso } from '@/lib/journal-format';
import { remittanceApi,type DeductionSnapshot,type Remittance } from '@/lib/api/payroll';
import { masterApi } from '@/lib/api/master-data';
import { rialValid } from './payroll-shared';

export function RemittanceDialog({snapshot,onClose,onSaved}:{snapshot:DeductionSnapshot;onClose:()=>void;onSaved:(row:Remittance)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [kind,setKind]=useState<'bank_account'|'cash_box'>('bank_account'),[instrument,setInstrument]=useState(''),[date,setDate]=useState(journalDateInput),[amount,setAmount]=useState(''),[reference,setReference]=useState(''),[evidence,setEvidence]=useState('');
  const key=useRef<string|null>(null),form=useFormSubmit('remittance');
  const accounts=useResource(can(kind==='bank_account'?'bank_accounts':'cashboxes','view')?`remittance-accounts:${id}:${kind}`:null,signal=>masterApi.list(id,kind,signal));
  async function save(){
    const errors:Record<string,string>={},iso=journalDateToIso(date);
    if(!iso)errors.paid_on='تاریخ معتبر وارد کنید.';if(!instrument)errors.instrument_id='حساب را انتخاب کنید.';if(!rialValid(amount)||BigInt(amount)<=0n)errors.amount_irr='مبلغ مثبت ریالی وارد کنید.';if(!reference.trim())errors.reference='مرجع الزامی است.';if(!evidence.trim())errors.evidence='مدرک الزامی است.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>remittanceApi.create(id,{year:snapshot.fiscal_year,month:snapshot.fiscal_month,branch_id:snapshot.branch_id,kind:snapshot.kind,paid_on:iso,instrument_kind:kind,instrument_id:instrument,amount_irr:amount,reference,evidence},key.current??=crypto.randomUUID()));if(result)onSaved(result);
  }
  return <Dialog open title={snapshot.kind==='insurance'?'پرداخت بدهی بیمه':'پرداخت مالیات حقوق'} onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>آماده‌سازی سند پرداخت</Button>}><div className="grid gap-3">
    <ChoiceField label="روش پرداخت" value={kind} options={[{value:"bank_account",label:"بانک"},{value:"cash_box",label:"صندوق"}]} onChange={value=>{setKind(value);setInstrument("");}}/>
    <SelectField id="remittance-instrument_id" label="حساب ریالی" placeholder="انتخاب حساب" value={instrument} options={(accounts.data??[]).filter(row=>row.is_active&&row.currency_code==='IRR'&&(row.branch_id===snapshot.branch_id||!row.branch_id)).map(row=>({value:row.id,label:row.name}))} onChange={event=>setInstrument(event.target.value)} error={form.fieldErrors.instrument_id}/>
    <TextField id="remittance-paid_on" label="تاریخ پرداخت (شمسی)" calendar ltr required value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.paid_on}/>
    <AmountField id="remittance-amount_irr" label="مبلغ پرداخت (ریال)" required value={amount} onValueChange={setAmount} error={form.fieldErrors.amount_irr}/>
    <TextField id="remittance-reference" label="مرجع پرداخت" required value={reference} onChange={event=>setReference(event.target.value)} maxLength={120} error={form.fieldErrors.reference}/>
    <TextAreaField id="remittance-evidence" label="مدرک پرداخت" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage>
  </div></Dialog>;
}
