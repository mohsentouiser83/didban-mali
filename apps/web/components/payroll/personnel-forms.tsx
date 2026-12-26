'use client';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { AmountField } from '@/components/ui/amount-field';
import { FormMessage, TextField, TextAreaField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { journalDateInput,journalDateToIso,latinDigits } from '@/lib/journal-format';
import { payrollApi,type Agreement,type AgreementInput,type Attendance,type AttendanceInput } from '@/lib/api/payroll';
import { attendanceLabels, rialValid,wageLabels } from './payroll-shared';

export function AgreementDialog({person,previous,onClose,onSaved}:{person:string;previous?:Agreement;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [day,setDay]=useState(String(previous?.wage_day_minutes??(previous?'':440)));
  const [values,setValues]=useState<AgreementInput>({version:previous?.version??0,reference:previous?.reference??'',signed_on:journalDateInput(),effective_from:journalDateInput(),effective_through:previous?.effective_through?journalDateInput(previous.effective_through):null,job_title:previous?.job_title??'',workplace:previous?.workplace??'',wage_basis:previous?.wage_basis??'monthly',base_wage_irr:previous?.base_wage_irr??'',fixed_benefits_irr:previous?.fixed_benefits_irr??'',wage_day_minutes:null,working_terms:previous?.working_terms??'',additional_terms:previous?.additional_terms??null,evidence:''});
  const form=useFormSubmit('agreement');
  function set<K extends keyof AgreementInput>(field:K,value:AgreementInput[K]){setValues(old=>({...old,[field]:value}));}
  async function save(){
    const errors:Record<string,string>={},signed=journalDateToIso(values.signed_on),start=journalDateToIso(values.effective_from),end=values.effective_through?journalDateToIso(values.effective_through):null;
    for(const key of ['reference','job_title','workplace','working_terms','evidence'] as const)if(!values[key].trim())errors[key]='این فیلد الزامی است.';
    if(!signed)errors.signed_on='تاریخ معتبر وارد کنید.';if(!start)errors.effective_from='تاریخ معتبر وارد کنید.';
    if(values.effective_through&&(!end||(start&&end<start)))errors.effective_through='تاریخ پایان معتبر وارد کنید.';
    if(!rialValid(values.base_wage_irr)||BigInt(values.base_wage_irr)<=0n)errors.base_wage_irr='مبلغ مثبت ریالی وارد کنید.';
    if(!rialValid(values.fixed_benefits_irr??''))errors.fixed_benefits_irr='مبلغ مزایا را وارد کنید. برای قرارداد بدون مزایا صفر وارد کنید.';
    const minutes=Number(latinDigits(day));
    if(!/^\d+$/.test(latinDigits(day))||minutes<1||minutes>1440)errors.wage_day_minutes='بین ۱ تا ۱۴۴۰ دقیقه وارد کنید.';
    if(Object.keys(errors).length||!signed||!start){form.reject(errors);return;}
    const result=await form.submit(()=>payrollApi.saveAgreement(id,person,{...values,wage_day_minutes:minutes,signed_on:signed,effective_from:start,effective_through:end,additional_terms:values.additional_terms?.trim()||null}));if(result)onSaved();
  }
  return <Dialog open title={previous?'ثبت نسخه جدید قرارداد':'ثبت قرارداد استخدام'} size="lg" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ثبت قرارداد</Button>}><div className="grid gap-3 sm:grid-cols-2">
    {([['reference','شماره قرارداد'],['signed_on','تاریخ امضا (شمسی)'],['effective_from','شروع اعتبار (شمسی)'],['effective_through','پایان اعتبار (شمسی)'],['job_title','عنوان شغلی'],['workplace','محل کار']] as const).map(([field,label])=><TextField key={field} id={`agreement-${field}`} required={field!=='effective_through'} label={label} value={values[field]??''} onChange={event=>set(field,event.target.value)} error={form.fieldErrors[field]} maxLength={field==='reference'?120:200}/>)}
    <SelectField id="agreement-wage_basis" label="مبنای مزد" value={values.wage_basis} onChange={event=>set('wage_basis',event.target.value as AgreementInput['wage_basis'])} options={Object.entries(wageLabels).map(([value,label])=>({value,label}))}/>
    <AmountField id="agreement-base_wage_irr" label="مزد پایه (ریال)" required value={values.base_wage_irr} onValueChange={value=>set('base_wage_irr',value)} error={form.fieldErrors.base_wage_irr}/>
    <AmountField id="agreement-fixed_benefits_irr" label="مزایای ثابت ۳۰ روز (ریال)" required value={values.fixed_benefits_irr??''} onValueChange={value=>set('fixed_benefits_irr',value)} error={form.fieldErrors.fixed_benefits_irr}/>
    <TextField id="agreement-wage_day_minutes" label="مبنای مزد روزانه (دقیقه)" required ltr inputMode="numeric" value={day} onChange={event=>setDay(event.target.value)} error={form.fieldErrors.wage_day_minutes}/>
    <div className="sm:col-span-2 grid gap-3"><TextAreaField id="agreement-working_terms" label="شرایط کار" required value={values.working_terms} maxLength={1000} onChange={event=>set('working_terms',event.target.value)} error={form.fieldErrors.working_terms}/><TextAreaField id="agreement-additional_terms" label="سایر شرایط" value={values.additional_terms??''} maxLength={1000} onChange={event=>set('additional_terms',event.target.value)} error={form.fieldErrors.additional_terms}/><TextAreaField id="agreement-evidence" label="مدرک قرارداد" required value={values.evidence} maxLength={240} onChange={event=>set('evidence',event.target.value)} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage></div>
  </div></Dialog>;
}

export function AttendanceDialog({person,previous,onClose,onSaved}:{person:string;previous?:Attendance;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [date,setDate]=useState(previous?journalDateInput(previous.work_date):journalDateInput());
  const [values,setValues]=useState(()=>Object.fromEntries(Object.keys(attendanceLabels).map(key=>[key,String(previous?.[key as keyof typeof attendanceLabels]??0)])) as Record<keyof typeof attendanceLabels,string>);
  const [evidence,setEvidence]=useState(previous?.evidence??'');
  const form=useFormSubmit('attendance');
  async function save(){
    const iso=journalDateToIso(date),errors:Record<string,string>={},numbers=Object.fromEntries(Object.entries(values).map(([key,value])=>[key,Number(latinDigits(value))])) as Omit<AttendanceInput,'version'|'evidence'>;
    if(!iso)errors.work_date='تاریخ معتبر وارد کنید.';
    for(const [key,value] of Object.entries(values))if(!/^\d{1,4}$/.test(latinDigits(value))||Number(latinDigits(value))>1440)errors[key]='دقیقه معتبر وارد کنید.';
    if(!evidence.trim())errors.evidence='مدرک کارکرد الزامی است.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>payrollApi.saveAttendance(id,person,iso,{...numbers,version:previous?.version??0,evidence}));if(result)onSaved();
  }
  return <Dialog open title={previous?'اصلاح کارکرد روزانه':'ثبت کارکرد روزانه'} onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ثبت کارکرد</Button>}><div className="grid gap-3 sm:grid-cols-2"><TextField id="attendance-work_date" label="تاریخ کارکرد (شمسی)" calendar required ltr value={date} readOnly={!!previous} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.work_date}/>{Object.entries(attendanceLabels).map(([key,label])=><TextField key={key} id={`attendance-${key}`} label={label} ltr inputMode="numeric" value={values[key as keyof typeof values]} onChange={event=>setValues(old=>({...old,[key]:event.target.value}))} error={form.fieldErrors[key]}/>)}<div className="sm:col-span-2"><TextAreaField id="attendance-evidence" label="مدرک کارکرد" required value={evidence} maxLength={240} onChange={event=>setEvidence(event.target.value)} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage></div></div></Dialog>;
}
