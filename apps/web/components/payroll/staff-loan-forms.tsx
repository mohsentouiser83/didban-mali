'use client';
import { useState,useRef } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { AmountField } from '@/components/ui/amount-field';
import { TextField,TextAreaField,FormMessage } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { journalDateInput,journalDateToIso } from '@/lib/journal-format';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { staffLoanApi,type StaffLoan,type StaffLoanInput,type StaffLoanEvent,type StaffLoanEventInput } from '@/lib/api/payroll';
import { masterApi } from '@/lib/api/master-data';
import { PayrollPeriodFields,usePayrollPeriod,rialValid } from './payroll-shared';

const eventLabels={disbursement:'پرداخت وام و مساعده',cash_repayment:'بازپرداخت نقدی',salary_offset:'کسر از حقوق'};
export function LoanCreateDialog({person,onClose,onSaved}:{person:string;onClose:()=>void;onSaved:(row:StaffLoan)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [kind,setKind]=useState<StaffLoanInput['kind']>('advance'),[date,setDate]=useState(journalDateInput),[principal,setPrincipal]=useState(''),[reference,setReference]=useState(''),[evidence,setEvidence]=useState('');
  const [installments,setInstallments]=useState([{due_on:journalDateInput(),principal_irr:''}]);
  const key=useRef<string|null>(null),form=useFormSubmit('loan-register');
  async function save(){
    const errors:Record<string,string>={},iso=journalDateToIso(date);
    if(!iso)errors.agreed_on='تاریخ معتبر وارد کنید.';if(!rialValid(principal)||BigInt(principal)<=0n)errors.principal_irr='مبلغ مثبت ریالی وارد کنید.';
    if(!reference.trim())errors.reference='مرجع الزامی است.';if(!evidence.trim())errors.evidence='مدرک الزامی است.';
    const rows=installments.map((row,index)=>{const due=journalDateToIso(row.due_on);if(!due)errors[`due-${index}`]='تاریخ معتبر وارد کنید.';if(!rialValid(row.principal_irr)||BigInt(row.principal_irr)<=0n)errors[`principal-${index}`]='مبلغ معتبر وارد کنید.';return {due_on:due??'',principal_irr:row.principal_irr};});
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    if(rows.reduce((total,row)=>total+BigInt(row.principal_irr),0n)!==BigInt(principal)){form.reject({principal_irr:'جمع اقساط باید برابر اصل وام باشد.'});return;}
    const result=await form.submit(()=>staffLoanApi.register(id,person,{kind,agreed_on:iso,principal_irr:principal,reference,evidence,installments:rows},key.current??=crypto.randomUUID()));if(result)onSaved(result);
  }
  return <Dialog open title="ثبت وام یا مساعده کارکنان" size="lg" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ثبت قرارداد وام</Button>}><div className="grid gap-3 sm:grid-cols-2">
    <SelectField id="loan-register-kind" label="نوع تعهد" value={kind} onChange={event=>setKind(event.target.value as StaffLoanInput['kind'])} options={[{value:'advance',label:'مساعده'},{value:'loan',label:'وام'}]}/>
    <TextField id="loan-register-agreed_on" label="تاریخ توافق (شمسی)" calendar ltr required value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.agreed_on}/>
    <AmountField id="loan-register-principal_irr" label="اصل وام (ریال)" required value={principal} onValueChange={setPrincipal} error={form.fieldErrors.principal_irr}/>
    <TextField id="loan-register-reference" label="مرجع" required value={reference} onChange={event=>setReference(event.target.value)} maxLength={120} error={form.fieldErrors.reference}/>
    <div className="sm:col-span-2 grid gap-3"><TextAreaField id="loan-register-evidence" label="مدرک توافق" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={form.fieldErrors.evidence}/><h3 className="font-medium">اقساط بازپرداخت</h3>
    {installments.map((row,index)=><div key={index} className="grid gap-2 rounded-control bg-canvas p-3 sm:grid-cols-[1fr_1fr_auto]"><TextField id={`loan-register-due-${index}`} label={`سررسید قسط ${toPersianDigits(String(index+1))}`} ltr value={row.due_on} onChange={event=>setInstallments(old=>old.map((item,i)=>i===index?{...item,due_on:event.target.value}:item))} error={form.fieldErrors[`due-${index}`]}/><AmountField id={`loan-register-principal-${index}`} label="مبلغ قسط (ریال)" value={row.principal_irr} onValueChange={value=>setInstallments(old=>old.map((item,i)=>i===index?{...item,principal_irr:value}:item))} error={form.fieldErrors[`principal-${index}`]}/>{installments.length>1&&<Button variant="secondary" className="self-end" onClick={()=>setInstallments(old=>old.filter((_,i)=>i!==index))}>حذف</Button>}</div>)}<Button variant="secondary" className="justify-self-start" disabled={installments.length>=120} onClick={()=>setInstallments(old=>[...old,{due_on:'',principal_irr:''}])}>افزودن قسط</Button><FormMessage>{form.formError}</FormMessage></div>
  </div></Dialog>;
}

export function LoanEventDialog({loan,kind,onClose,onSaved}:{loan:StaffLoan;kind:StaffLoanEventInput['kind'];onClose:()=>void;onSaved:(event:StaffLoanEvent)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const period=usePayrollPeriod(true),[date,setDate]=useState(journalDateInput),[amount,setAmount]=useState(kind==='disbursement'?loan.principal_irr:''),[evidence,setEvidence]=useState(''),[position,setPosition]=useState('');
  const [instrumentKind,setInstrumentKind]=useState<'bank_account'|'cash_box'>('bank_account'),[instrument,setInstrument]=useState('');
  const instruments=useResource(kind!=='salary_offset'&&can(instrumentKind==='bank_account'?'bank_accounts':'cashboxes','view')?`loan-instruments:${id}:${instrumentKind}`:null,signal=>masterApi.list(id,instrumentKind,signal));
  const key=useRef<string|null>(null),form=useFormSubmit('staff-loan-event');
  async function save(){
    const errors:Record<string,string>={},iso=journalDateToIso(date);
    if(!iso)errors.document_date='تاریخ معتبر وارد کنید.';if(!rialValid(amount)||BigInt(amount)<=0n)errors.amount_irr='مبلغ مثبت وارد کنید.';if(!evidence.trim())errors.evidence='مدرک الزامی است.';
    if(kind!=='disbursement'&&!position)errors.installment_position='قسط را انتخاب کنید.';
    if(kind!=='salary_offset'&&!instrument)errors.instrument_id='حساب را انتخاب کنید.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>staffLoanApi.prepare(id,loan.employee_id,loan.id,{kind,document_date:iso,amount_irr:amount,evidence,installment_position:position?Number(position):null,instrument_kind:kind==='salary_offset'?null:instrumentKind,instrument_id:kind==='salary_offset'?null:instrument,fiscal_year:kind==='salary_offset'?period.numericYear:null,fiscal_month:kind==='salary_offset'?period.month:null},key.current??=crypto.randomUUID()));if(result)onSaved(result);
  }
  return <Dialog open title={eventLabels[kind]} onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>آماده‌سازی پیش‌نویس</Button>}><div className="grid gap-3">
    <TextField id="staff-loan-event-document_date" label="تاریخ عملیات (شمسی)" calendar required ltr value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.document_date}/>
    <AmountField id="staff-loan-event-amount_irr" label="مبلغ (ریال)" required value={amount} onValueChange={setAmount} error={form.fieldErrors.amount_irr}/>
    {kind!=='disbursement'&&<SelectField id="staff-loan-event-installment_position" label="قسط" placeholder="انتخاب قسط" value={position} options={loan.installments.filter(row=>BigInt(row.remaining_irr)>0n).map(row=>({value:String(row.position),label:`${formatDate(row.due_on)} · مانده ${formatOrderAmount(row.remaining_irr)}`}))} onChange={event=>setPosition(event.target.value)} error={form.fieldErrors.installment_position}/>}
    {kind==='salary_offset'?<PayrollPeriodFields {...period}/>:<><SelectField id="staff-loan-event-instrument_kind" label="نوع حساب" value={instrumentKind} options={[{value:'bank_account',label:'بانک'},{value:'cash_box',label:'صندوق'}]} onChange={event=>{setInstrumentKind(event.target.value as typeof instrumentKind);setInstrument('');}}/><SelectField id="staff-loan-event-instrument_id" label="حساب ریالی" placeholder="انتخاب حساب" value={instrument} options={(instruments.data??[]).filter(row=>row.is_active&&row.currency_code==='IRR'&&(row.branch_id===loan.branch_id||!row.branch_id)).map(row=>({value:row.id,label:row.name}))} onChange={event=>setInstrument(event.target.value)} error={form.fieldErrors.instrument_id}/></>}
    <TextAreaField id="staff-loan-event-evidence" label="مدرک عملیات" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage>
  </div></Dialog>;
}
