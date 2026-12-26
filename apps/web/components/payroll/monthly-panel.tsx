'use client';

import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence } from '@/components/ui/dialog';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { MonthlyWork, Payslip } from '@/lib/api/payroll';
import { errorMessage } from '@/lib/api/messages';
import type { MasterRecord } from '@/lib/api/master-data';
import type { Resource } from '@/hooks/use-resource';
import { PayrollPeriodFields, type usePayrollPeriod } from './payroll-shared';
import { WorkEntry, methodLabels, numberLabel } from './work-entry';
import { WorkSummary } from './work-summary';
import { CalculationDialog } from './calculation-dialog';

export function MonthlyPanel({person,period,work,slip,onConfirmed}:{
  person:MasterRecord;period:ReturnType<typeof usePayrollPeriod>;work:Resource<MonthlyWork>;
  slip:Resource<Payslip|null>;onConfirmed:()=>void;
}){
  const {can}=useCompany();
  const toast=useToast();
  const [dialog,setDialog]=useState<'entry'|'calculate'|null>(null);
  const state=work.data;
  const editable=person.is_active&&state&&!state.closed&&!work.loading&&!work.error;
  const canEdit=editable&&can('attendance',state.version?'edit':'create');
  const completeTerms=state?.segments.every(row=>row.wage_day_minutes!==null&&row.fixed_benefits_irr!==null);
  const canCalculate=editable&&state.saved&&!state.stale&&completeTerms&&can('payslips','view')&&can('payslips','create')
    &&can('journals','view')&&can('journals','create')&&!slip.loading&&!slip.error;
  const context={person:person.id,year:period.numericYear,month:period.month,onClose:()=>setDialog(null)};
  return <Panel className="grid gap-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <PanelTitle>کارکرد ماهانه</PanelTitle>
      <div className="flex flex-wrap gap-2">
        {canEdit&&<Button variant={canCalculate?'secondary':'primary'} onClick={()=>setDialog('entry')}>
          {state.version?'اصلاح کارکرد':'ثبت کارکرد ماهانه'}
        </Button>}
        {canCalculate&&<Button onClick={()=>setDialog('calculate')}>{state.confirmed?'بازمحاسبه حقوق':'محاسبه حقوق'}</Button>}
      </div>
    </div>
    <PayrollPeriodFields {...period} id="work-month"/>
    {work.loading?<SkeletonRows/>:work.error?<ErrorState message={errorMessage(work.error)}
      action={<Button onClick={work.reload}>تلاش مجدد</Button>}/>:state&&<>
      <div className="flex flex-wrap items-center gap-2">
        {state.saved&&<span className="text-sm">{methodLabels[state.saved.method]} · نسخهٔ {numberLabel(state.version)}</span>}
        {state.saved&&<Badge tone={state.confirmed?'success':'warning'}>
          {state.stale?'نیازمند بازبینی':state.confirmed?'تأییدشده':'در انتظار تأیید'}
        </Badge>}
        {state.closed&&<Badge tone="neutral">بسته</Badge>}
      </div>
      {state.stale&&<p className="text-sm text-danger">قرارداد یا کارکرد روزانه تغییر کرده است. کارکرد ماهانه را دوباره ثبت کنید.</p>}
      {!completeTerms&&
        <p className="text-sm text-danger">برای محاسبه، مزایای ثابت و دقایق مبنای مزد روزانه را در اصلاحیهٔ قرارداد ثبت کنید.</p>}
      <WorkSummary work={state}/>
      <DialogPresence>{dialog==='entry'&&<WorkEntry {...context} work={state} onSaved={saved=>{
        setDialog(null);work.setData(saved);toast.success('کارکرد ماهانه ثبت شد.');
      }}/>}</DialogPresence>
      <DialogPresence>{dialog==='calculate'&&<CalculationDialog {...context} work={state}
        prior={slip.data?.evidence.calculation?.rules} onSaved={()=>{
          setDialog(null);work.reload();slip.reload();onConfirmed();toast.success('کارکرد تأیید و پیش‌نویس فیش آماده شد.');
        }}/>}</DialogPresence>
    </>}
  </Panel>;
}
