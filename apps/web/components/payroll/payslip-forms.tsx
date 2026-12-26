'use client';
import { ChoiceField } from '@/components/ui/choice-field';
import { useState,useRef } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { TextField,TextAreaField,FormMessage } from '@/components/ui/field';
import { AmountField } from '@/components/ui/amount-field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { journalDateInput,journalDateToIso } from '@/lib/journal-format';
import { componentLabels,payrollApi,type Agreement,type Components,type Payslip,type PaymentInput } from '@/lib/api/payroll';
import { masterApi } from '@/lib/api/master-data';
import { rialValid } from './payroll-shared';

export function PayslipDialog({mode,person,year,month,previous,agreements,onClose,onSaved}:{mode:"regular"|"termination";person:string;year:number;month:number;previous?:Payslip;agreements:Agreement[];onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const prior=previous?.evidence;
  const [values,setValues]=useState<Components>(()=>Object.fromEntries(Object.keys(componentLabels).map(key=>[key,prior?.amounts[key as keyof Components]??'0'])) as Components);
  const [attendance,setAttendance]=useState(prior?.attendance_evidence??''),[rates,setRates]=useState(prior?.rates_evidence??''),[due,setDue]=useState(prior?.payment_due_date?journalDateInput(prior.payment_due_date):'');
  const ending=mode==="termination";
  const calculated=!!prior?.calculation;
  const [agreement,setAgreement]=useState(String(prior?.termination?.agreement_version??agreements[0]?.version??'')),[lastDay,setLastDay]=useState(prior?.termination?journalDateInput(prior.termination.last_work_day):journalDateInput()),[terminationEvidence,setTerminationEvidence]=useState(prior?.termination?.evidence??''),[provision,setProvision]=useState(prior?.termination?.provision_irr??'0');
  const form=useFormSubmit('slip');
  async function save(){
    const errors:Record<string,string>={},dueIso=due?journalDateToIso(due):null,lastIso=ending?journalDateToIso(lastDay):null;
    for(const [key,value] of Object.entries(values))if(!rialValid(value))errors[key]='مبلغ ریالی معتبر وارد کنید.';
    if(!attendance.trim())errors.attendance_evidence='مدرک کارکرد الزامی است.';
    if(!rates.trim())errors.rates_evidence='مدرک نرخ‌ها الزامی است.';
    if(due&&!dueIso)errors.payment_due_date='تاریخ معتبر وارد کنید.';
    if(ending){if(!lastIso)errors.last_work_day='تاریخ معتبر وارد کنید.';if(!agreement)errors.agreement_version='نسخه قرارداد را انتخاب کنید.';if(!terminationEvidence.trim())errors.termination_evidence='مدرک پایان خدمت الزامی است.';if(!rialValid(provision))errors.provision_irr='مبلغ معتبر وارد کنید.';}
    if(Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>payrollApi.prepare(id,person,year,month,{version:previous?.journal.version??null,components:values,attendance_evidence:attendance,rates_evidence:rates,payment_due_date:dueIso,termination:ending&&lastIso?{agreement_version:Number(agreement),last_work_day:lastIso,evidence:terminationEvidence,provision_irr:provision}:null}));if(result)onSaved();
  }
  return <Dialog open title={ending?"آماده‌سازی تسویه پایان خدمت":"آماده‌سازی فیش و سند تعهد حقوق"} size="lg" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>آماده‌سازی پیش‌نویس</Button>}><div className="grid gap-3 sm:grid-cols-2">
    {Object.entries(componentLabels).filter(([field])=>!calculated||field==="severance_irr").map(([field,label])=><AmountField key={field} id={`slip-${field}`} label={`${label} (ریال)`} value={values[field as keyof Components]} onValueChange={value=>setValues(old=>({...old,[field]:value}))} error={form.fieldErrors[field]}/>)}
    <TextField id="slip-payment_due_date" label="سررسید پرداخت (شمسی)" calendar ltr value={due} onChange={event=>setDue(event.target.value)} error={form.fieldErrors.payment_due_date}/>
    <div className="sm:col-span-2 grid gap-3">{!calculated&&<><TextAreaField id="slip-attendance_evidence" label="مدرک کارکرد و محاسبه حقوق" required value={attendance} onChange={event=>setAttendance(event.target.value)} maxLength={240} error={form.fieldErrors.attendance_evidence}/><TextAreaField id="slip-rates_evidence" label="مدرک نرخ‌ها و قواعد دوره" required value={rates} maxLength={240} onChange={event=>setRates(event.target.value)} error={form.fieldErrors.rates_evidence}/></>}

    {ending&&<div className="grid gap-3 sm:grid-cols-2"><SelectField id="slip-agreement_version" label="نسخه قرارداد" value={agreement} options={agreements.map(row=>({value:String(row.version),label:`${row.reference} · نسخه ${row.version}`}))} onChange={event=>setAgreement(event.target.value)} error={form.fieldErrors.agreement_version}/><TextField id="slip-last_work_day" label="آخرین روز کار (شمسی)" calendar ltr value={lastDay} onChange={event=>setLastDay(event.target.value)} error={form.fieldErrors.last_work_day}/><AmountField id="slip-provision_irr" label="ذخیره سنوات قابل مصرف (ریال)" value={provision} onValueChange={setProvision} error={form.fieldErrors.provision_irr}/><TextAreaField id="slip-termination_evidence" label="مدرک پایان خدمت" required value={terminationEvidence} onChange={event=>setTerminationEvidence(event.target.value)} maxLength={240} error={form.fieldErrors.termination_evidence}/></div>}<FormMessage>{form.formError}</FormMessage></div>
  </div></Dialog>;
}

export function PaymentDialog({person,year,month,onClose,onSaved}:{person:string;year:number;month:number;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [kind,setKind]=useState<PaymentInput['instrument_kind']>('bank_account'),[instrument,setInstrument]=useState(''),[date,setDate]=useState(journalDateInput),[amount,setAmount]=useState(''),[reference,setReference]=useState(''),[evidence,setEvidence]=useState('');
  const key=useRef<string|null>(null);
  const choices=useResource(can(kind==='bank_account'?'bank_accounts':'cashboxes','view')?`payroll-instruments:${id}:${kind}`:null,signal=>masterApi.list(id,kind,signal));
  const form=useFormSubmit('payroll-payment');
  async function save(){
    const errors:Record<string,string>={},iso=journalDateToIso(date);
    if(!iso)errors.payment_date='تاریخ معتبر وارد کنید.';if(!instrument)errors.instrument_id='حساب را انتخاب کنید.';
    if(!rialValid(amount)||BigInt(amount)<=0n)errors.amount_irr='مبلغ مثبت ریالی وارد کنید.';
    if(!reference.trim())errors.reference='مرجع الزامی است.';if(!evidence.trim())errors.evidence='مدرک الزامی است.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>payrollApi.createPayment(id,person,year,month,{payment_date:iso,instrument_kind:kind,instrument_id:instrument,amount_irr:amount,reference,evidence},key.current??=crypto.randomUUID()));if(result)onSaved();
  }
  return <Dialog open title="ثبت پرداخت حقوق" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>آماده‌سازی سند پرداخت</Button>}><div className="grid gap-3">
    <ChoiceField label="روش پرداخت" value={kind} options={[{value:"bank_account",label:"بانک"},{value:"cash_box",label:"صندوق"}]} onChange={value=>{setKind(value);setInstrument("");}}/>
    <SelectField id="payroll-payment-instrument_id" label="حساب" required value={instrument} placeholder="انتخاب حساب" options={(choices.data??[]).filter(row=>row.is_active&&row.currency_code==='IRR').map(row=>({value:row.id,label:row.name}))} onChange={event=>setInstrument(event.target.value)} error={form.fieldErrors.instrument_id}/>
    <TextField id="payroll-payment-payment_date" label="تاریخ پرداخت (شمسی)" calendar ltr required value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.payment_date}/>
    <AmountField id="payroll-payment-amount_irr" label="مبلغ پرداخت (ریال)" required value={amount} onValueChange={setAmount} error={form.fieldErrors.amount_irr}/>
    <TextField id="payroll-payment-reference" label="مرجع پرداخت" required value={reference} onChange={event=>setReference(event.target.value)} maxLength={120} error={form.fieldErrors.reference}/>
    <TextAreaField id="payroll-payment-evidence" label="مدرک پرداخت" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage>
  </div></Dialog>;
}
