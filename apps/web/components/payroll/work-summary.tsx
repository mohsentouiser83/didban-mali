import type { MonthlyWork, PayrollCalculation, WorkSnapshot, WorkTotals } from '@/lib/api/payroll';
import { componentLabels } from '@/lib/api/payroll';
import { formatOrderAmount } from '@/lib/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { attendanceLabels, wageLabels } from './payroll-shared';
import { intervalLabel, methodLabels, numberLabel } from './work-entry';

const labels = {
  worked_days:'روزهای کار',paid_days:'روزهای با حقوق',absence_days:'روزهای غیبت',
  ...attendanceLabels,shortage_minutes:'کسری کار (دقیقه)',units:'تعداد واحد کار',
};
const sum = (rows:WorkTotals[],key:keyof WorkTotals)=>rows.reduce((total,row)=>total+row[key],0);

export function WorkSummary({work}:{work:MonthlyWork}){
  const daily=work.segments.map(row=>row.daily);
  const direct=work.direct?.segments;
  const selected=work.saved?.segments;
  const recorded=work.segments.reduce((count,row)=>count+row.recorded_days,0);
  const showDaily=recorded>0;
  const completedDaily=work.saved?.method==='daily'&&!work.stale?selected:undefined;
  const reference=completedDaily??daily;
  if(!selected&&!showDaily)return <p className="text-sm text-muted">برای این ماه کارکردی ثبت نشده است.</p>;
  return <div className="grid gap-3">
    {showDaily&&<p className="text-sm text-muted">{numberLabel(recorded)} رکورد روزانه در {numberLabel(work.segments.reduce((total,row)=>total+row.days,0))} روز قرارداد</p>}
    <Table caption="مقایسه کارکرد ماهانه">
      <THead><tr><TH>شرح</TH>{direct&&<TH>ثبت مستقیم</TH>}{showDaily&&<TH>رکوردهای روزانه</TH>}
        {direct&&showDaily&&<TH>اختلاف مستقیم با {completedDaily?'جمع تکمیلی':'روزانه'}</TH>}
        {completedDaily&&<TH>جمع با روزهای تکمیلی</TH>}
      </tr></THead>
      <tbody>{Object.entries(labels).map(([field,label])=>{
        const key=field as keyof WorkTotals;
        if(key==='units'&&!work.segments.some(row=>row.wage_basis==='piecework'))return null;
        const compare=key!=='absence_days'&&key!=='units';
        const diff=direct&&showDaily&&(compare||completedDaily)?sum(direct,key)-sum(reference,key):null;
        return <TR key={field}><TD>{label}</TD>
          {direct&&<TD>{numberLabel(sum(direct,key))}</TD>}
          {showDaily&&<TD>{compare?numberLabel(sum(daily,key)):'—'}</TD>}
          {direct&&showDaily&&<TD>{diff===null?'—':<bdi dir="ltr" className={diff?'font-medium text-warning':''}>{numberLabel(diff)}</bdi>}</TD>}
          {completedDaily&&<TD>{numberLabel(sum(completedDaily,key))}</TD>}
        </TR>;
      })}</tbody>
    </Table>
    {work.saved&&<p className="text-sm">مدرک کارکرد {work.saved.evidence}</p>}
  </div>;
}

export function WorkDetails({snapshot}:{snapshot:WorkSnapshot}){
  return <div className="grid gap-3">
    <p className="font-medium">{methodLabels[snapshot.method]} · {snapshot.evidence}</p>
    {snapshot.segments.map(row=><section key={row.agreement_version} className="grid gap-2 rounded-control border border-border bg-surface p-3">
      <h3 className="font-medium">{intervalLabel(row)}</h3>
      <p className="text-sm">{wageLabels[row.wage_basis]} · {formatOrderAmount(row.base_wage_irr)}</p>
      <p className="text-sm">مزایای ثابت ۳۰ روز {row.fixed_benefits_irr===null?'نامشخص':formatOrderAmount(row.fixed_benefits_irr)}</p>
      <p className="text-sm">مبنای مزد روزانه {row.wage_day_minutes===null?'نامشخص':numberLabel(row.wage_day_minutes)+' دقیقه'}</p>
      {row.paid_rest_days>0&&<p className="text-sm">تعطیل با حقوق {numberLabel(row.paid_rest_days)} روز</p>}
      <div className="grid gap-2 text-sm sm:grid-cols-2">
        {Object.entries(labels).map(([field,label])=>field==='units'&&row.wage_basis!=='piecework'?null:
          <p key={field}>{label} {numberLabel(row[field as keyof WorkTotals])}</p>)}
      </div>
    </section>)}
  </div>;
}

const percent=(basisPoints:number)=>toPersianDigits(String(basisPoints/100).replace('.','٫'))+'٪';
export function CalculationDetails({review}:{review:PayrollCalculation}){
  const {rules,work,amounts}=review;
  return <div className="grid gap-4">
    <p className="font-medium">کارکرد نسخهٔ {numberLabel(review.work_version)} · {methodLabels[work.method]}</p>
    <div className="grid gap-3">
      {work.segments.map((row,index)=><section key={row.agreement_version} className="grid gap-2 rounded-control border border-border bg-surface p-3">
        <h3 className="font-medium">{intervalLabel(row)}</h3>
        <dl className="grid gap-2 text-sm">
          {(['base_wage_irr','benefits_irr','overtime_irr'] as const).map(key=>
            <div key={key} className="flex flex-wrap justify-between gap-2">
              <dt>{componentLabels[key]}</dt><dd>{formatOrderAmount(review.breakdown[index][key])}</dd>
            </div>)}
        </dl>
      </section>)}
    </div>
    <div className="grid gap-2 text-sm sm:grid-cols-2">
      <p>مبنای بیمه {formatOrderAmount(review.bases.insurance)}</p>
      <p>مبنای مالیات {formatOrderAmount(review.bases.tax)}</p>
      <p>بیمه سهم کارمند {percent(rules.employee_bps)}</p>
      <p>بیمه سهم کارفرما {percent(rules.employer_bps)}</p>
      <p>ضریب اضافه‌کاری {percent(rules.overtime_bps)}</p>
      <p>اعتبار نرخ‌ها {formatDate(rules.effective_from)} تا {formatDate(rules.effective_through)}</p>
      <p>خارج از شمول بیمه {formatOrderAmount(rules.insurance_excluded_irr)}</p>
      <p>سقف بیمه {rules.insurance_cap_irr?formatOrderAmount(rules.insurance_cap_irr):'بدون سقف'}</p>
      <p>خارج از شمول مالیات {formatOrderAmount(rules.tax_excluded_irr)}</p>
      {rules.tax_bands.map((band,index)=><p key={index}>
        {band.upper_irr?`تا ${formatOrderAmount(band.upper_irr)}`:'باقی‌ماندهٔ درآمد مشمول'} · {percent(band.rate_bps)}
      </p>)}
      <p className="sm:col-span-2">مدرک نرخ‌ها {rules.evidence}</p>
    </div>
    <dl className="grid gap-2 text-sm">
      {Object.entries({...componentLabels,gross_irr:'ناخالص',net_irr:'خالص پرداختنی'}).map(([key,label])=>
        <div key={key} className={`flex flex-wrap justify-between gap-2 border-t border-border pt-2 ${key==='net_irr'?'font-bold':''}`}>
          <dt>{label}</dt><dd>{formatOrderAmount(amounts[key as keyof typeof amounts])}</dd>
        </div>)}
    </dl>
  </div>;
}
