'use client';
import { detailIcon } from '@/components/ui/detail';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { journalDateInput, latinDigits } from '@/lib/journal-format';
import { toPersianDigits } from '@/lib/format';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import type { Journal } from '@/lib/api/journals';

export const wageLabels={monthly:'ماهانه',daily:'روزانه',hourly:'ساعتی',piecework:'کارمزدی'};
export const attendanceLabels={regular_minutes:'کارکرد عادی (دقیقه)',overtime_minutes:'اضافه‌کاری (دقیقه)',paid_leave_minutes:'مرخصی با حقوق (دقیقه)',unpaid_leave_minutes:'مرخصی بدون حقوق (دقیقه)'};
export const rialValid=(value:string)=>/^\d{1,24}$/.test(value);
export function usePayrollPeriod(transaction = false){
  const {year:activeYear}=useCompanyPeriod();
  const [selectedYear,setYear]=useState<string|null>(null);
  const [month,setMonth]=useState(Number(latinDigits(journalDateInput()).split('/')[1]));
  const year=(transaction ? selectedYear : null)??String(activeYear??latinDigits(journalDateInput()).split('/')[0]);
  const numericYear=Number(latinDigits(year));
  return {year,month,setYear:transaction?setYear:undefined,setMonth,numericYear,valid:/^\d{1,4}$/.test(latinDigits(year))&&numericYear>0};
}
export function PayrollPeriodFields({year,month,setYear,setMonth,id="payroll-month"}:{id?:string;year:string;month:number;setYear?: (value:string)=>void;setMonth:(value:number)=>void}){
  return <div className="grid gap-3 sm:grid-cols-2">{setYear&&<TextField id="payroll-year" label="سال مالی" ltr value={year} onChange={event=>setYear(event.target.value)} inputMode="numeric"/>}<SelectField id={id} label="ماه دوره مالی" value={String(month)} onChange={event=>setMonth(Number(event.target.value))} options={Array.from({length:12},(_,i)=>({value:String(i+1),label:toPersianDigits(String(i+1))}))}/></div>;
}
export function PayrollPosting({journal,onPost,onSaved}:{journal:Journal;onPost:()=>Promise<unknown>;onSaved:()=>void}){
  const [open,setOpen]=useState(false);
  const {busy,formError,submit}=useFormSubmit('payroll-post');
  async function post(){const result=await submit(onPost);if(result){setOpen(false);onSaved();}}
  return <><Button icon={detailIcon('status')} onClick={()=>setOpen(true)}>تأیید و ثبت قطعی</Button><DialogPresence>{open&&<Dialog open title="تأیید ثبت قطعی سند حقوق" size="lg" onClose={()=>{if(!busy)setOpen(false);}} footer={<><Button variant="cancel" onClick={()=>setOpen(false)} disabled={busy}>انصراف</Button><Button busy={busy} onClick={post}>ثبت قطعی نسخه {toPersianDigits(String(journal.version))}</Button></>}><JournalPostingReview journal={journal}/><FormMessage>{formError}</FormMessage></Dialog>}</DialogPresence></>;
}
