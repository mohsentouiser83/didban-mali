'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { SectionTabs } from '@/components/ui/section-tabs';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import {
  payrollApi, type DailyCoverage, type MonthlyWork, type WorkMethod, type WorkSegment,
  type WorkTotals,
} from '@/lib/api/payroll';
import { formatDate, toPersianDigits } from '@/lib/format';
import { latinDigits } from '@/lib/journal-format';
import { attendanceLabels, wageLabels } from './payroll-shared';

const directFields = {
  worked_days: 'روزهای کار',
  paid_days: 'روزهای با حقوق',
  absence_days: 'روزهای غیبت',
  ...attendanceLabels,
  shortage_minutes: 'کسری کار روزهای با حقوق (دقیقه)',
};
const coverageFields = {
  paid_rest_days: 'تعطیل با حقوق',
  absence_days: 'غیبت',
  unpaid_days: 'سایر روزهای بدون حقوق',
};
export const methodLabels = {direct:'ثبت مستقیم', daily:'جمع کارکرد روزانه'};
export const numberLabel = (value:number) => toPersianDigits(String(value));
export const intervalLabel = (row:WorkSegment) =>
  `قرارداد ${numberLabel(row.agreement_version)} · ${formatDate(row.start_date)} تا ${formatDate(row.end_date)}`;

type Inputs = Record<string,string>;
function fields(method:WorkMethod, segment:WorkSegment) {
  const labels = method==='direct' ? directFields : coverageFields;
  if(method==='direct' && segment.wage_basis==='hourly'){
    return Object.entries({...labels,paid_rest_days:'تعطیل با حقوق (روز)'});
  }
  return Object.entries(segment.wage_basis==='piecework' ? {...labels,units:'تعداد واحد کار'} : labels);
}

function initialValues(work:MonthlyWork, method:WorkMethod) {
  const saved = method==='direct' ? work.direct : work.saved;
  return work.segments.map(segment=>{
    const row = saved?.method===method && saved.segments.find(item=>
      item.agreement_version===segment.agreement_version &&
      item.start_date===segment.start_date && item.end_date===segment.end_date);
    const input = row && saved?.input.find(item=>item.agreement_version===row.agreement_version);
    const values:Inputs = {};
    for(const [field] of fields(method, segment)){
      const previous = input?.[field as keyof typeof input];
      values[field] = previous===undefined ? '' : String(previous);
    }
    return values;
  });
}

export function WorkEntry({work,person,year,month,onSaved,onClose}:{
  work:MonthlyWork; person:string; year:number; month:number;
  onSaved:(state:MonthlyWork)=>void; onClose:()=>void;
}){
  const {company:{company_id:id}} = useCompany();
  const [method,setMethod] = useState<WorkMethod>(work.saved?.method??'direct');
  const [values,setValues] = useState(()=>({
    direct:initialValues(work,'direct'), daily:initialValues(work,'daily'),
  }));
  const [evidence,setEvidence] = useState({
    direct:work.direct?.evidence??'',daily:work.saved?.method==='daily'?work.saved.evidence:'',
  });
  const form = useFormSubmit('work');

  async function save(){
    const errors:Record<string,string> = {};
    const input = work.segments.map((row,index)=>{
      const data = values[method][index];
      const result:Record<string,number> = {agreement_version:row.agreement_version};
      for(const [field,raw] of Object.entries(data)){
        const value = Number(latinDigits(raw));
        const max = field==='units'?10**12:field.endsWith('_days')?row.days:row.days*1440;
        if(!/^\d+$/.test(latinDigits(raw))||value>max)errors[`${method}-${index}-${field}`]='مقدار معتبر وارد کنید.';
        result[field] = value;
      }
      if(method==='daily' && result.paid_rest_days+result.absence_days+result.unpaid_days!==row.unclassified_days)
        errors[`daily-${index}-paid_rest_days`]='مجموع باید برابر روزهای تعیین‌تکلیف‌نشده باشد.';
      if(method==='direct' && (result.regular_minutes<result.worked_days||result.regular_minutes>result.worked_days*1440))
        errors[`direct-${index}-regular_minutes`]='تعداد روزهای کار و دقایق کار عادی را بررسی کنید.';
      if(method==='direct' && (result.paid_days<result.worked_days+(result.paid_rest_days??0)||result.paid_days+result.absence_days>row.days))
        errors[`direct-${index}-paid_days`]='روزهای با حقوق و غیبت را بررسی کنید.';
      return result as WorkTotals|DailyCoverage;
    });
    if(!evidence[method].trim())errors.evidence='مدرک کارکرد الزامی است.';
    if(Object.keys(errors).length){form.reject(errors);return;}
    const saved=await form.submit(()=>payrollApi.saveMonthlyWork(id,person,year,month,{
      method,input,evidence:evidence[method],version:work.version,source_digest:work.source_digest,
    }));
    if(saved)onSaved(saved);
  }

  return <Dialog open size="lg" title="کارکرد ماهانه" onClose={()=>{if(!form.busy)onClose();}}
    footer={<Button busy={form.busy} onClick={save}>ثبت کارکرد ماهانه</Button>}>
    <SectionTabs label="روش ثبت کارکرد" value={method} onChange={value=>{
      setMethod(value as WorkMethod);form.clearErrors();
    }} sections={(['direct','daily'] as const).map(mode=>({
      value:mode,label:methodLabels[mode],content:<div className="grid gap-4">
        {mode==='direct'&&<p className="text-sm text-muted">روزهای با حقوق شامل کار، مرخصی با حقوق و تعطیل با حقوق است. کسری را فقط برای همین روزها وارد کنید.</p>}
        {mode==='daily'&&work.segments.some(segment=>!segment.recorded_days)&&
          <p className="text-sm text-danger">برای هر بازهٔ قرارداد، دست‌کم یک رکورد روزانه لازم است.</p>}
        {work.segments.map((segment,index)=><section key={segment.agreement_version} className="grid gap-3">
          <h3 className="font-medium">{intervalLabel(segment)}</h3>
          <p className="text-sm text-muted">{wageLabels[segment.wage_basis]} · {numberLabel(segment.days)} روز
            {mode==='daily'&&` · ${numberLabel(segment.recorded_days)} رکورد روزانه · ${numberLabel(segment.unclassified_days)} روز تعیین‌تکلیف‌نشده`}
          </p>
          {mode==='daily'&&<div className="grid gap-2 text-sm sm:grid-cols-2">
            {Object.entries(attendanceLabels).map(([field,label])=><p key={field}>{label} {numberLabel(segment.daily[field as keyof WorkTotals])}</p>)}
          </div>}
          <div className="grid gap-3 sm:grid-cols-2">
            {fields(mode,segment).map(([field,label])=>{
              const key=`${mode}-${index}-${field}`;
              return <TextField key={key} id={`work-${key}`} label={label} required ltr inputMode="numeric"
                value={values[mode][index][field]} error={form.fieldErrors[key]} onChange={event=>{
                  const raw=event.target.value;
                  setValues(old=>({...old,[mode]:old[mode].map((item,i)=>i===index?{...item,[field]:raw}:item)}));
                }}/>;
            })}
          </div>
        </section>)}
      </div>,
    }))}/>
    <div className="mt-4 grid gap-3">
      <TextAreaField id="work-evidence" label="مدرک کارکرد" required maxLength={240} value={evidence[method]}
        onChange={event=>setEvidence({...evidence,[method]:event.target.value})} error={form.fieldErrors.evidence}/>
      <FormMessage>{form.formError}</FormMessage>
    </div>
  </Dialog>;
}
