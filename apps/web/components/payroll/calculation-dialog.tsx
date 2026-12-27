'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { AmountField } from '@/components/ui/amount-field';
import { FormMessage, TextField, TextAreaField } from '@/components/ui/field';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { payrollApi, type MonthlyWork, type PayrollCalculation, type PayrollRules } from '@/lib/api/payroll';
import { journalDateInput, journalDateToIso, latinDigits } from '@/lib/journal-format';
import { CalculationDetails, WorkDetails } from './work-summary';
import { numberLabel } from './work-entry';
import { rialValid } from './payroll-shared';

const rates = {
  employee_bps:'بیمه سهم کارمند (درصد)',
  employer_bps:'بیمه سهم کارفرما (درصد)',
  overtime_bps:'ضریب اضافه‌کاری (درصد)',
};
const amounts = {
  insurance_excluded_irr:'خارج از شمول بیمه (ریال)',
  insurance_cap_irr:'سقف مبنای بیمه (ریال)',
  tax_excluded_irr:'خارج از شمول مالیات (ریال)',
  bonus_irr:'پاداش (ریال)',
};
const dates = {
  effective_from:'شروع اعتبار نرخ‌ها',
  effective_through:'پایان اعتبار نرخ‌ها',
  payment_due_date:'سررسید پرداخت',
};
const percent = (value?:number)=>value===undefined?'':String(value/100);
function basisPoints(raw:string){
  const value=latinDigits(raw).replace('٫','.');
  if(!/^\d{1,4}(\.\d{1,2})?$/.test(value))return -1;
  const [whole,fraction='']=value.split('.');
  return Number(whole)*100+Number(fraction.padEnd(2,'0'));
}

export function CalculationDialog({work,person,year,month,prior,annualOvertime,onClose,onSaved}:{
  work:MonthlyWork; person:string; year:number; month:number; prior?:PayrollRules;
  annualOvertime?:number;
  onClose:()=>void; onSaved:()=>void;
}){
  const {company:{company_id:id}}=useCompany();
  const form=useFormSubmit('rules');
  const [review,setReview]=useState<PayrollCalculation>();
  const [fields,setFields]=useState({
    effective_from:journalDateInput(prior?.effective_from??work.source.start_date),
    effective_through:journalDateInput(prior?.effective_through??work.source.end_date),
    payment_due_date:prior?.payment_due_date?journalDateInput(prior.payment_due_date):'',
    evidence:prior?.evidence??'',
    employee_bps:percent(prior?.employee_bps),employer_bps:percent(prior?.employer_bps),
    overtime_bps:percent(prior?.overtime_bps??annualOvertime??14000),
    insurance_excluded_irr:prior?.insurance_excluded_irr??'0',
    insurance_cap_irr:prior?.insurance_cap_irr??'',
    tax_excluded_irr:prior?.tax_excluded_irr??'0',bonus_irr:prior?.bonus_irr??'0',
  });
  const [bands,setBands]=useState(()=>prior?.tax_bands.map(row=>({
    upper:row.upper_irr??'',rate:percent(row.rate_bps),
  }))??[{upper:'',rate:''}]);
  function change(key:string,value:string){setFields(old=>({...old,[key]:value}));}
  function editBand(index:number,field:'rate'|'upper',value:string){
    setBands(old=>old.map((row,i)=>i===index?{...row,[field]:value}:row));
  }
  async function preview(){
    const errors:Record<string,string>={};
    const from=journalDateToIso(fields.effective_from),through=journalDateToIso(fields.effective_through);
    const due=fields.payment_due_date?journalDateToIso(fields.payment_due_date):null;
    if(!from||from>work.source.start_date)errors.effective_from='شروع اعتبار باید پیش از شروع ماه یا در همان روز باشد.';
    if(!through||through<work.source.end_date)errors.effective_through='اعتبار نرخ‌ها باید تا پایان ماه ادامه داشته باشد.';
    if(fields.payment_due_date&&(!due||due<work.source.end_date))errors.payment_due_date='سررسید معتبر وارد کنید.';
    for(const key of Object.keys(rates) as (keyof typeof rates)[]){
      const value=basisPoints(fields[key]);
      if(key==='overtime_bps'?value<14000||value>100000:value<0||value>10000)errors[key]='درصد معتبر وارد کنید.';
    }
    for(const key of Object.keys(amounts) as (keyof typeof amounts)[]){
      if(key==='insurance_cap_irr'&&!fields[key])continue;
      if(!rialValid(fields[key])||(key==='insurance_cap_irr'&&BigInt(fields[key])===0n))errors[key]='مبلغ معتبر وارد کنید.';
    }
    let lower=0n;
    const tax_bands=bands.map((row,i)=>{
      const last=i===bands.length-1,rate=basisPoints(row.rate);
      if(!last){
        if(!rialValid(row.upper)||BigInt(row.upper)<=lower)errors[`upper-${i}`]='سقف باید از پلهٔ قبل بیشتر باشد.';
        else lower=BigInt(row.upper);
      }
      if(rate<0||rate>10000)errors[`rate-${i}`]='درصد معتبر وارد کنید.';
      return {upper_irr:last?null:row.upper,rate_bps:rate};
    });
    if(!fields.evidence.trim())errors.evidence='مدرک نرخ‌ها الزامی است.';
    if(Object.keys(errors).length||!from||!through){form.reject(errors);return;}
    const rules:PayrollRules={
      ...fields,effective_from:from,effective_through:through,payment_due_date:due,
      employee_bps:basisPoints(fields.employee_bps),employer_bps:basisPoints(fields.employer_bps),
      overtime_bps:basisPoints(fields.overtime_bps),insurance_cap_irr:fields.insurance_cap_irr||null,tax_bands,
    };
    const result=await form.submit(()=>payrollApi.preview(id,person,year,month,work.version,rules));
    if(result)setReview(result);
  }
  async function confirm(){
    if(!review)return;
    const saved=await form.submit(()=>payrollApi.confirm(id,person,year,month,review));
    if(saved)onSaved();
  }
  return <Dialog open size="lg" title={review?'تأیید کارکرد و پیش‌نویس فیش':'محاسبه حقوق'}
    onClose={()=>{if(!form.busy)onClose();}}
    footer={review?<><Button variant="cancel" disabled={form.busy} onClick={()=>{form.clearErrors();setReview(undefined);}}>اصلاح نرخ‌ها</Button>
      <Button busy={form.busy} onClick={confirm}>تأیید کارکرد و تهیه فیش</Button></>:
      <Button busy={form.busy} onClick={preview}>پیش‌نمایش حقوق</Button>}>
    {review?<><CalculationDetails review={review}/><div className="mt-4"><WorkDetails snapshot={review.work}/></div></>:
      <div className="grid gap-4">
        <WorkDetails snapshot={work.saved!}/>
        <div className="grid gap-3 sm:grid-cols-2">
          {Object.entries(dates).map(([field,label])=><TextField key={field} id={`rules-${field}`}
            label={label} calendar ltr required={field!=='payment_due_date'} value={fields[field as keyof typeof fields]}
            error={form.fieldErrors[field]} onChange={event=>change(field,event.target.value)}/>)}
          {Object.entries(rates).map(([field,label])=><TextField key={field} id={`rules-${field}`}
            label={label} required ltr inputMode="decimal" value={fields[field as keyof typeof fields]}
            error={form.fieldErrors[field]} onChange={event=>change(field,event.target.value)}/>)}
          {Object.entries(amounts).map(([field,label])=><AmountField key={field} id={`rules-${field}`}
            label={label} required={field!=='insurance_cap_irr'} hint={field==='insurance_cap_irr'?'خالی برای بدون سقف':undefined}
            value={fields[field as keyof typeof fields]} error={form.fieldErrors[field]} onValueChange={value=>change(field,value)}/>)}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-medium">پله‌های مالیات ماهانه</h3>
          <Button variant="secondary" disabled={bands.length>=20} onClick={()=>setBands(old=>[...old.slice(0,-1),{upper:'',rate:''},old[old.length-1]])}>افزودن پله</Button>
        </div>
        {bands.map((row,i)=><div key={i} className="grid items-end gap-3 sm:grid-cols-2">
          {i<bands.length-1?<AmountField id={`rules-upper-${i}`} label={`سقف پلهٔ ${numberLabel(i+1)} (ریال)`} required
            value={row.upper} error={form.fieldErrors[`upper-${i}`]} onValueChange={value=>editBand(i,'upper',value)}/>:
            <p className="text-sm">باقی‌ماندهٔ درآمد مشمول</p>}
          <TextField id={`rules-rate-${i}`} label={`نرخ پلهٔ ${numberLabel(i+1)} (درصد)`} required inputMode="decimal" ltr
            value={row.rate} error={form.fieldErrors[`rate-${i}`]} onChange={event=>editBand(i,'rate',event.target.value)}/>
          {i<bands.length-1&&<Button variant="ghost" onClick={()=>setBands(old=>old.filter((_,index)=>i!==index))}>حذف پلهٔ {numberLabel(i+1)}</Button>}
        </div>)}
        <TextAreaField id="rules-evidence" label="مدرک نرخ‌ها و قواعد دوره" required maxLength={240}
          value={fields.evidence} error={form.fieldErrors.evidence} onChange={event=>change('evidence',event.target.value)}/>
      </div>}
    <FormMessage>{form.formError}</FormMessage>
  </Dialog>;
}
