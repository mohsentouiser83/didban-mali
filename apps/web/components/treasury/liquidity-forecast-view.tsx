'use client';
import { CourseDownIcon as TrendDownIcon } from '@solar-icons/react/linear/course-down';
import { DangerTriangleIcon as WarningIcon } from '@solar-icons/react/line-duotone/danger-triangle';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { MetricCard, MetricGrid } from '@/components/ui/metric-card';
import { GraphUpIcon as ChartLineIcon } from '@solar-icons/react/bold-duotone/graph-up';
import { useState, useRef } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { FinanceWorkAction } from '@/components/finance-work/work-case-form';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { PageHeader } from '@/components/ui/page-header';
import { TreasuryRegisterNavigation } from '@/components/treasury/treasury-register-navigation';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { liquidityApi, type Driver, type Forecast, type ForecastDay, type Projection } from '@/lib/api/liquidity';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso, tehranIsoToday } from '@/lib/journal-format';
import { CashSummary, Coverage, liquidityLabel, liquidityModules, money, MoneyCard, MoneyMetric } from './liquidity-shared';

export function LiquidityForecastView(){
  const iso = useReportDate('as_of');
  return <LiquidityForecast key={iso} iso={iso} />;
}

function LiquidityForecast({ iso }: { iso: string }) {
  const {company:{company_id:id},can}=useCompany();
  const router=useRouter();
  const saveKey=useRef<{date:string;key:string}|null>(null);
  const {busy: saving,formError: saveError,submit: saveSubmit}=useFormSubmit('forecast-save');
  const permitted=liquidityModules.every(module=>can(module,'view'));
  const future = Boolean(iso && iso > tehranIsoToday());
  const forecast=useResource(permitted&&iso&&!future?`forecast:${id}:${iso}`:null,signal=>liquidityApi.forecast(id,iso!,signal));
  const [comparison,setComparison]=useState<Forecast|null>(null),[creating,setCreating]=useState(false);
  const [selected,setSelected]=useState<ForecastDay|null>(null),[unknown,setUnknown]=useState<Driver[]|null>(null);
  const base=`/companies/${id}/treasury/liquidity`;
  const result=comparison?.as_of===iso?comparison:null;
  async function save(){
    if(!forecast.data)return;
    const cutoff=forecast.data.as_of;
    if(saveKey.current?.date!==cutoff)saveKey.current={date:cutoff,key:crypto.randomUUID()};
    const result=await saveSubmit(()=>liquidityApi.saveForecast(id,cutoff,saveKey.current!.key));
    if(result)router.push(`${base}/forecast/snapshots/${result.id}?as_of=${result.as_of}`);
  }
  return <>
    <PageHeader icon={<ChartLineIcon size={24}/>} title="پیش‌بینی نقدینگی ۳۰ روزه" actions={<>{forecast.data&&<><Button onClick={()=>setCreating(true)}>مقایسه سناریو</Button>{can('cash_forecasts','create')&&<Button variant="secondary" busy={saving} onClick={save}>ذخیره پیش‌بینی مبنا</Button>}</>}</>}/>
    <TreasuryRegisterNavigation current={'liquidity/forecast'} />
    {future && <ErrorState message="برای پیش‌بینی، تاریخ امروز یا یکی از روزهای گذشته را انتخاب کنید."/>}
    <FormMessage>{saveError}</FormMessage>
    {!permitted?<ErrorState message="دسترسی لازم برای مشاهده پیش‌بینی نقدینگی وجود ندارد."/>:forecast.loading?<SkeletonRows/>:forecast.error?<ErrorState message={errorMessage(forecast.error)} action={<Button onClick={forecast.reload}>تلاش مجدد</Button>}/>:forecast.data&&<>
      <CashSummary position={forecast.data.opening}/><Coverage limits={[...new Set([...forecast.data.baseline.coverage_limits,...forecast.data.unavailable_sources])]}/>
      <ProjectionPanel title="پیش‌بینی مبنا" projection={forecast.data.baseline} onDay={setSelected} onUnknown={setUnknown} action={<div className="flex flex-wrap gap-2">
        {forecast.data.baseline.first_floor_shortfall && <FinanceWorkAction key={`floor:${forecast.data.as_of}`} source={{kind:'cash_floor',as_of:forecast.data.as_of}} label="پیگیری کسری حداقل نقدینگی"/>}
        {forecast.data.baseline.first_negative_cash && <FinanceWorkAction key={`cash:${forecast.data.as_of}`} source={{kind:'negative_cash',as_of:forecast.data.as_of}} label="پیگیری کمبود وجه نقد"/>}
      </div>}/>
      {result?.scenarios.map(scenario=><ProjectionPanel key={scenario.name} title={scenario.name} projection={scenario.projection} onDay={setSelected} onUnknown={setUnknown} action={<Button variant="secondary" onClick={()=>setComparison(null)}>حذف مقایسه</Button>}/>)}
    </>}
    <DialogPresence>{selected&&<Dialog open title={`جزئیات جریان نقدی ${formatDate(selected.day)}`} size="lg" onClose={()=>setSelected(null)}><DriverTable rows={selected.drivers}/></Dialog>}</DialogPresence>
    <DialogPresence>{unknown&&<Dialog open title="جریان‌های نقدی بدون زمان یا مبلغ معتبر" size="lg" onClose={()=>setUnknown(null)}><DriverTable rows={unknown}/></Dialog>}</DialogPresence>
    <DialogPresence>{creating&&forecast.data&&<ScenarioDialog forecast={forecast.data} onClose={()=>setCreating(false)} onCompared={value=>{setComparison(value);setCreating(false);}}/>}</DialogPresence>
  </>;
}
function ProjectionPanel({title,projection,onDay,onUnknown,action}:{title:string;projection:Projection;onDay:(day:ForecastDay)=>void;onUnknown:(drivers:Driver[])=>void;action?:React.ReactNode}){
  const dated=(value:Projection['first_floor_shortfall'])=>value?<><MoneyMetric value={value.amount_irr} /><p className="basis-full text-xs font-normal text-muted">{formatDate(value.day)}</p></>:projection.closing_irr===null?'نامشخص':'—';
  return <Panel className="grid gap-4">
    <div className="flex flex-wrap justify-between gap-2"><PanelTitle>{title}</PanelTitle>{action}</div>
    <MetricGrid>
      <MoneyCard label="مانده پایان افق" icon={ChartLineIcon} value={projection.closing_irr} />
      <MetricCard label="کمترین مانده" icon={TrendDownIcon} value={JSON.stringify(projection.lowest_balance)}>{dated(projection.lowest_balance)}</MetricCard>
      <MetricCard label="اولین کسری حداقل عملیاتی" icon={WarningIcon} value={JSON.stringify(projection.first_floor_shortfall)}>{dated(projection.first_floor_shortfall)}</MetricCard>
      <MetricCard label="اولین کسری وجه نقد" icon={WalletIcon} value={JSON.stringify(projection.first_negative_cash)}>{dated(projection.first_negative_cash)}</MetricCard>
    </MetricGrid>
    <Coverage limits={projection.coverage_limits}/>
    {projection.unknown_drivers.length>0&&<Button className="justify-self-start" variant="secondary" onClick={()=>onUnknown(projection.unknown_drivers)}>مشاهده جریان‌های نامشخص</Button>}
    <Table stickyFirstColumn caption="پیش‌بینی روزانه (ریال)" className="[&_table]:min-w-[700px]"><THead><tr><TH>روز</TH><TH>ورودی معلوم</TH><TH>خروجی معلوم</TH><TH>مانده پایان روز</TH><TH>کسری حداقل عملیاتی</TH><TH>کسری وجه نقد</TH></tr></THead><tbody>{projection.days.map(day=><TR key={day.day} detail={() => onDay(day)}><TD><TableDataButton onClick={()=>onDay(day)}>{formatDate(day.day)}</TableDataButton></TD><TD>{money(day.known_inflow_irr)}</TD><TD>{money(day.known_outflow_irr)}</TD><TD>{money(day.closing_irr)}</TD><TD>{money(day.operating_floor_shortfall_irr)}</TD><TD>{money(day.negative_cash_shortfall_irr)}</TD></TR>)}</tbody></Table>
  </Panel>;
}
function DriverTable({rows}:{rows:Driver[]}){
  return <Table caption="منابع جریان نقدی" className="[&_table]:min-w-[550px]" emptyContent={<EmptyState title="جریان معلومی برای این روز ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>نوع</TH><TH>مبلغ (ریال)</TH><TH>تاریخ مورد انتظار</TH><TH>محدودیت</TH></tr></THead><tbody>{rows.length ? rows.map((driver,index)=><TR key={index}><TD>{driver.reference}</TD><TD>{liquidityLabel(driver.kind)} · {driver.direction==='inflow'?'ورودی':'خروجی'}</TD><TD>{money(driver.amount_irr)}</TD><TD>{driver.expected_date?formatDate(driver.expected_date):'نامشخص'}</TD><TD>{driver.missing?liquidityLabel(driver.missing):'—'}</TD></TR>) : null}</tbody></Table>;
}
function ScenarioDialog({forecast,onClose,onCompared}:{forecast:Forecast;onClose:()=>void;onCompared:(value:Forecast)=>void}){
  const {company:{company_id:id}}=useCompany();
  const drivers=[...forecast.baseline.days.flatMap(day=>day.drivers),...forecast.baseline.unknown_drivers].filter(driver=>driver.amount_irr!==null);
  const [name,setName]=useState(''),[driver,setDriver]=useState('');
  const [date, setDate] = useState(() => {
    const next = new Date(forecast.as_of);
    next.setUTCDate(next.getUTCDate() + 1);
    return journalDateInput(next.toISOString().slice(0, 10));
  });
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('liquidity-scenario', { scenarios: 'driver' });
  async function compare(){
    const iso=journalDateToIso(date),selected=driver===''?undefined:drivers[Number(driver)],errors:Record<string,string>={};
    if(!name.trim())errors.name='نام سناریو را وارد کنید.';
    if(!selected)errors.driver='جریان نقدی را انتخاب کنید.';
    if(!iso||iso<=forecast.as_of)errors.expected_date='تاریخی پس از مبنا وارد کنید.';
    if(Object.keys(errors).length||!iso||!selected){reject(errors);return;}
    const result=await submit(()=>liquidityApi.compare(id,forecast.as_of,name.trim(),[{kind:selected.kind,source_id:selected.source_id,position:selected.position,expected_date:iso}]));
    if(result)onCompared(result);
  }
  return <Dialog open title="مقایسه سناریوی تغییر تاریخ جریان نقدی" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} disabled={!drivers.length} onClick={compare}>مقایسه</Button>}><div className="grid gap-3">
    {!drivers.length && <EmptyState title="جریان نقدی با مبلغ مشخص برای مقایسه وجود ندارد." />}
    <TextField id="liquidity-scenario-name" label="نام سناریو" required value={name} onChange={event=>setName(event.target.value)} maxLength={120} error={fieldErrors.name}/>
    <SelectField id="liquidity-scenario-driver" label="جریان نقدی" required placeholder="انتخاب جریان" value={driver} options={drivers.map((row,index)=>({value:String(index),label:`${row.reference} · ${liquidityLabel(row.kind)} · ${money(row.amount_irr)}`}))} onChange={event=>setDriver(event.target.value)} error={fieldErrors.driver}/>
    <TextField id="liquidity-scenario-expected_date" label="تاریخ جدید (شمسی)" calendar required ltr value={date} onChange={event=>setDate(event.target.value)} error={fieldErrors.expected_date}/>
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
