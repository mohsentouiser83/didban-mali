'use client';

import { CalendarMarkIcon as CalendarDotsIcon } from '@solar-icons/react/line-duotone/calendar-mark';
import { GraphUpIcon as ChartLineIcon } from '@solar-icons/react/bold-duotone/graph-up';
import { DollarMinimalisticIcon as CurrencyCircleDollarIcon } from '@solar-icons/react/line-duotone/dollar-minimalistic';
import { GlobalIcon as GlobeIcon } from '@solar-icons/react/line-duotone/global';
import { ListUnorderedIcon as ListBulletsIcon } from '@solar-icons/react/linear/list-unordered';
import { CourseDownIcon as TrendDownIcon } from '@solar-icons/react/linear/course-down';
import { CourseUpIcon as TrendUpIcon } from '@solar-icons/react/linear/course-up';
import { SectionTabs, TabContent } from '@/components/ui/section-tabs';

import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { AmountField } from '@/components/ui/amount-field';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField, TextAreaField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { TreasuryRegisterNavigation } from './treasury-register-navigation';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import type { ListStatistics } from '@/components/ui/list-statistics';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource, type Resource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { accessApi } from '@/lib/api/access';
import { masterApi, type Currency } from '@/lib/api/master-data';
import { fxRatesApi, revaluationApi, type FxRate, type RevaluationKind } from '@/lib/api/fx-rates';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, parseOrderDecimal } from '@/lib/trade-orders';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { TreasuryRecord, TreasurySummary } from './treasury-summary';
import { TreasuryEntry } from './treasury-entry';
import type { Journal } from '@/lib/api/journals';

function revaluationRow(row: { currency_code: string; before_irr: string; after_irr: string }) {
  const change = BigInt(row.after_irr) - BigInt(row.before_irr);
  return { ids: { currency: row.currency_code }, groups: [change > 0n ? 'increase' : change < 0n ? 'decrease' : 'unchanged'] };
}

function limitation(value:string){
  const [code,detail]=value.split(':',2);
  const labels:Record<string,string>={missing_closing_rate:'نرخ پایان دوره ثبت نشده است',missing_account_mapping:'حساب پیش‌فرض عملیاتی تعریف نشده است',fractional_rial_conversion:'تبدیل ارزی به مبلغ صحیح ریال امکان‌پذیر نیست',closing_date_already_revalued:'در این تاریخ تسعیر ثبت شده است',later_fx_activity:'گردش ارزی بعدی وجود دارد',later_instrument_revaluation:'تسعیر حساب در تاریخی بعد ثبت شده است',original_currency_balance_unverified:'مانده ارز اصلی قابل تأیید نیست'};
  return `${labels[code]??code}${detail?` · ${detail}`:''}`;
}
const invoiceViewModules=['treasury','settlements','journals','purchasing','sales'];
const instrumentViewModules=['treasury','journals','bank_accounts','cashboxes'];

export function ExchangeView(){
  const {company:{company_id:id},can}=useCompany();
  const canViewRates = can('exchange_rates', 'view') && can('currencies', 'view');
  const [section, setSection] = useState(canViewRates ? 'rates' : 'revaluation');
  const [creating, setCreating] = useState<FxRate | true>();
  const currencies = useResource(canViewRates ? `currencies:${id}` : null, signal => masterApi.currencies(id, signal));
  const rates = useResource(canViewRates ? `fx-rates:${id}` : null, signal => fxRatesApi.listAll(id, signal));
  const rateOptions = (currencies.data ?? []).filter(row => row.code !== 'IRR');
  const options=[...(invoiceViewModules.every(module=>can(module,'view'))?[{value:'invoices',label:'مانده فاکتور‌های ارزی'}]:[]),...(instrumentViewModules.every(module=>can(module,'view'))?[{value:'instruments',label:'بانک و صندوق ارزی'}]:[])];
  const [kind,setKind]=useState<RevaluationKind>((options[0]?.value??'invoices') as RevaluationKind),[date,setDate]=useState(journalDateInput),[branch,setBranch]=useState(''),[draft,setDraft]=useState<Journal|null>(null);
  const iso=journalDateToIso(date);
  const branches=useResource(can('branches','view')?`treasury-branches:${id}`:null,(signal)=>accessApi.listBranches(id,{signal}));
  const instruments=useResource(kind==='instruments'&&can('bank_accounts','view')?`treasury-banks:${id}`:null,(signal)=>masterApi.list(id,'bank_account',signal));
  const cash=useResource(kind==='instruments'&&can('cashboxes','view')?`treasury-cash:${id}`:null,(signal)=>masterApi.list(id,'cash_box',signal));
  const preview=useResource(iso&&options.some(row=>row.value===kind)?`fx-preview:${id}:${kind}:${iso}:${branch}`:null,(signal)=>revaluationApi.preview(id,kind,iso!,branch,signal));
  const {busy,formError,submit,clearErrors}=useFormSubmit('revaluation'),toast=useToast();
  const rows=preview.data?.closing_positions?.length?preview.data.closing_positions:preview.data?.lines??[];
  const positions=preview.data?.positions??[];
  const revaluationStatistics: ListStatistics = { metrics: [
    { label: 'تعداد ردیف‌ها', kind: 'count', icon: ListBulletsIcon },
    { label: 'ارزهای متمایز', kind: 'distinct', icon: CurrencyCircleDollarIcon, by: 'currency' },
    { label: 'افزایش ارزش', kind: 'count', icon: TrendUpIcon, group: 'increase' },
    { label: 'کاهش ارزش', kind: 'count', icon: TrendDownIcon, group: 'decrease' },
  ] };
  const hasChanges=kind==='invoices'?(preview.data?.lines?.length??0)>0:positions.some(row=>row.before_irr!==row.after_irr);
  const canPrepare=can(kind === 'invoices' ? 'invoice_revaluation' : 'instrument_revaluation','create')&&can('journals','create')&&hasChanges&&!preview.data?.limitations.length;
  async function prepare(){
    if(!preview.data||!canPrepare)return;
    const result=await submit(()=>revaluationApi.prepare(id,kind,{as_of:preview.data!.as_of,branch_id:preview.data!.branch_id,digest:preview.data!.digest}));
    if(result){setDraft(result.journal);toast.success('پیش‌نویس تسعیر آماده شد.');}
  }
  function change(){setDraft(null);clearErrors();}
  if (creating && canViewRates && can('exchange_rates', 'edit')) return <RateEntry
    currencies={rateOptions} previous={creating === true ? undefined : creating}
    onClose={() => setCreating(undefined)} onSaved={() => { setCreating(undefined); rates.reload(); }} />;
  return <>
    <PageHeader title="ارز و تسعیر مانده‌ها" icon={<CurrencyCircleDollarIcon size={24}/>}
      actions={section === 'rates' && canViewRates && can('exchange_rates', 'edit') && rateOptions.length > 0
        ? <Button onClick={() => setCreating(true)}>ثبت نرخ</Button> : undefined}/>
    <TreasuryRegisterNavigation current="exchange" />
    <SectionTabs label="عملیات ارز" value={section} onChange={setSection} sections={[
      { value: "rates", label: "نرخ ارز", content: canViewRates && <RatesPanel rates={rates} currencies={currencies} onRevise={can('exchange_rates', 'edit') ? setCreating : undefined}/> },
      { value: "revaluation", label: "تسعیر مانده‌ها", content: options.length>0&&<Panel className="grid gap-4">
        <PanelTitle>تسعیر مانده ارزی در تاریخ پایان دوره</PanelTitle>
        <div className="grid gap-3 sm:grid-cols-3">
        <ViewTabs className="sm:col-span-full" label="نوع مانده" value={kind} options={options} onChange={value=>{setKind(value as RevaluationKind);change();}}/>
        <TextField id="fx-revaluation-date" label="تاریخ مبنا (شمسی)" calendar required ltr value={date} onChange={event=>{setDate(event.target.value);change();}} error={!iso?'تاریخ معتبر وارد کنید.':undefined}/>
        {branches.data?.length?<SelectField id="fx-revaluation-branch" label="شعبه" value={branch} options={[{value:'',label:'شعبه مرکزی'},...branches.data.map(row=>({value:row.id,label:row.name}))]} onChange={event=>{setBranch(event.target.value);change();}}/>:null}
        </div>
        <TabContent value={kind} className="grid gap-4">{preview.loading?<SkeletonRows/>:preview.error?<ErrorState message={errorMessage(preview.error)} action={<Button onClick={preview.reload}>تلاش مجدد</Button>}/>:preview.data&&<>
        {preview.data.limitations.length>0&&<ul className="grid gap-2 rounded-control bg-warning-soft p-3 text-warning text-sm">{preview.data.limitations.map(value=><li key={value}>{limitation(value)}</li>)}</ul>}
        {kind==='invoices'?<Table stickyFirstColumn caption="مانده‌های ارزی مطالبات و بدهی‌ها" statistics={revaluationStatistics} emptyContent={<EmptyState icon={<CurrencyCircleDollarIcon size={40}/>} title="مانده ارزی قابل تسعیر یافت نشد"/>} className="[&_table]:min-w-[700px]"><THead><tr><TH>مبنا</TH><TH>مانده ارز</TH><TH>نرخ و نسخه</TH><TH>ارزش قبل (ریال)</TH><TH>ارزش پس از تسعیر (ریال)</TH><TH>تفاوت</TH></tr></THead><tbody>{rows.map((row,index)=><TR key={`${row.invoice_id}:${index}`} statistics={revaluationRow(row)} detail={`/companies/${id}/journals/${row.invoice_journal_id}`}><TD><TableDataLink href={`/companies/${id}/journals/${row.invoice_journal_id}`}>{row.supplier_credit?'مطالبه از تأمین‌کننده':row.customer_credit?'اعتبار مشتری':row.direction==='receipt'?'مطالبه':'بدهی'}</TableDataLink></TD><TD>{toPersianDigits(row.original_open)} <bdi>{row.currency_code}</bdi></TD><TD>{formatOrderAmount(row.rate_irr)}<p className="text-xs text-muted">{row.rate_source} · نسخه {toPersianDigits(String(row.rate_version))}</p></TD><TD>{formatOrderAmount(row.before_irr)}</TD><TD>{formatOrderAmount(row.after_irr)}</TD><TD>{formatOrderAmount(row.delta_irr)}</TD></TR>)}</tbody></Table>:
        <Table stickyFirstColumn caption="مانده بانک و صندوق ارزی" statistics={revaluationStatistics} emptyContent={<EmptyState icon={<CurrencyCircleDollarIcon size={40}/>} title="مانده ارزی قابل تسعیر یافت نشد"/>} className="[&_table]:min-w-[680px]"><THead><tr><TH>حساب</TH><TH>مانده ارزی</TH><TH>نرخ و نسخه</TH><TH>ارزش قبل</TH><TH>ارزش پس از تسعیر</TH><TH>تفاوت</TH></tr></THead><tbody>{positions.map((row,index)=><TR key={`${row.instrument_id}:${index}`} statistics={revaluationRow(row)}><TD>{[...(instruments.data??[]),...(cash.data??[])].find(x=>x.id===row.instrument_id)?.name??'—'}</TD><TD>{toPersianDigits(row.original_balance)} <bdi>{row.currency_code}</bdi></TD><TD>{formatOrderAmount(row.rate_irr)}<p className="text-xs text-muted">{row.rate_source} · نسخه {toPersianDigits(String(row.rate_version))}</p></TD><TD>{formatOrderAmount(row.before_irr)}</TD><TD>{formatOrderAmount(row.after_irr)}</TD><TD>{formatOrderAmount((BigInt(row.after_irr)-BigInt(row.before_irr)).toString())}</TD></TR>)}</tbody></Table>}
        {!hasChanges&&!preview.data.limitations.length&&<p className="text-sm text-muted">تعدیلی برای این مبنا لازم نیست.</p>}
        {canPrepare&&<Button className="justify-self-start" busy={busy} onClick={prepare}>آماده‌سازی پیش‌نویس تسعیر</Button>}
        <FormMessage>{formError}</FormMessage>
        </>}
        {draft&&<div className="grid gap-3 rounded-panel border border-border bg-surface p-4"><h3 className="font-medium">پیش‌نویس سند تسعیر</h3><JournalPostingReview journal={draft}/></div>}
        </TabContent></Panel> }
    ]}/>

  </>;
}

function RatesPanel({ rates, currencies, onRevise }: {
  onRevise?: (rate: FxRate) => void;
  rates: Resource<FxRate[]>;
  currencies: Resource<Currency[]>;
}){
  const {company:{company_id:id}}=useCompany();
  const [selected, setSelected] = useState<(NonNullable<typeof rates.data>)[number]>();
  return <Panel className="grid gap-3">
    <div className="flex flex-wrap justify-between gap-2"><PanelTitle>نرخ‌های ثبت‌شده ارز</PanelTitle><ButtonLink href={`/companies/${id}/settings/currencies`}>تعریف ارز و منبع نرخ</ButtonLink></div>
    {rates.loading||currencies.loading?<SkeletonRows/>:rates.error?<ErrorState message={errorMessage(rates.error)} action={<Button onClick={rates.reload}>تلاش مجدد</Button>}/>:currencies.error?<ErrorState message={errorMessage(currencies.error)} action={<Button onClick={currencies.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption="سوابق نرخ ارز"
        statistics={{ metrics: [
          { label: 'تعداد نرخ‌ها', kind: 'count', icon: ChartLineIcon },
          { label: 'ارزهای متمایز', kind: 'distinct', icon: CurrencyCircleDollarIcon, by: 'currency' },
          { label: 'منابع نرخ', kind: 'distinct', icon: GlobeIcon, by: 'source' },
          { label: 'تاریخ‌های اثر', kind: 'distinct', icon: CalendarDotsIcon, by: 'date' },
        ] }}><THead><tr><TH type="options">ارز</TH><TH>تاریخ اثر</TH><TH>نرخ (ریال)</TH><TH>منبع</TH><TH>نسخه</TH><TH>مدرک</TH></tr></THead><tbody>{rates.data?.map(row=><TR key={`${row.currency_code}:${row.effective_date}:${row.version}`} detail={() => setSelected(row)} statistics={{ ids: { currency: row.currency_code, source: row.source, date: row.effective_date } }}><TD><Button variant="ghost" onClick={() => setSelected(row)}>{row.currency_code}</Button></TD><TD>{formatDate(row.effective_date)}</TD><TD>{formatOrderAmount(row.rate_irr)}</TD><TD>{row.source}</TD><TD>{toPersianDigits(String(row.version))}</TD><TD>{row.source_evidence}</TD></TR>)}</tbody></Table>}
    {selected && <Dialog open placement="end" title="جزئیات نرخ ارز"
      footer={onRevise && <Button onClick={() => onRevise(selected)}>ثبت نسخهٔ جدید</Button>} onClose={() => setSelected(undefined)}>
      <TreasuryRecord embedded label="نرخ تبدیل به ریال" amount={selected.rate_irr} fields={[
        ['ارز', selected.currency_code, 'type'],
        ['تاریخ اثر', formatDate(selected.effective_date), 'date'],
        ['نسخه', toPersianDigits(String(selected.version)), 'version'],
        ['منبع نرخ', selected.source, 'source'],
        ['مدرک نرخ', selected.source_evidence, 'evidence'],
        ...(selected.reason ? [['دلیل ثبت', selected.reason, 'note'] as const] : []),
      ]} />
    </Dialog>}
  </Panel>;
}

function RateEntry({currencies,previous,onClose,onSaved}:{previous?:FxRate;currencies:Currency[];onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [currency,setCurrency]=useState(previous?.currency_code ?? '');
  const [date,setDate]=useState(() => journalDateInput(previous?.effective_date)),[rate,setRate]=useState(previous?.rate_irr ?? ''),[source,setSource]=useState(previous?.source ?? ''),[evidence,setEvidence]=useState(''),[reason,setReason]=useState('');
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('rate-create'),toast=useToast();
  const manual = Boolean(currency && source.trim() && source.trim() !== currencies.find(row => row.code === currency)?.default_rate_source);
  const value = parseOrderDecimal(rate, true);
  async function save(){
    const iso=journalDateToIso(date),errors:Record<string,string>={};
    if(!currency)errors.currency='ارز را انتخاب کنید.';
    if(!iso)errors.effective_date='تاریخ معتبر وارد کنید.';
    if(!value || value === '0')errors.rate_irr='نرخ مثبت معتبر وارد کنید.';
    if(!source.trim())errors.source='منبع نرخ را وارد کنید.';
    if(!evidence.trim())errors.source_evidence='مدرک نرخ را وارد کنید.';
    if(manual && !reason.trim())errors.reason='علت استفاده از منبع غیرپیش‌فرض را وارد کنید.';
    if(!iso || !value || Object.keys(errors).length){reject(errors);return;}
    const result=await submit(()=>fxRatesApi.create(id,currency,{effective_date:iso,rate_irr:value,source:source.trim(),source_evidence:evidence.trim(),reason:reason.trim()||null}));
    if(result){toast.success('نسخه نرخ ثبت شد.');onSaved();}
  }
  return <TreasuryEntry id="rate-create" title={previous ? 'ثبت نسخهٔ جدید نرخ ارز' : 'ثبت نرخ ارز'}
    icon={<CurrencyCircleDollarIcon size={24}/>} onClose={onClose} busy={busy} save={save}
    submitLabel="ثبت نرخ" summaryLabel="خلاصهٔ نرخ" summary={<TreasurySummary label="نرخ تبدیل به ریال" amount={value && value !== '0' ? value : null} />}>
    <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
    <SelectField id="rate-create-currency" label="ارز" required disabled={Boolean(previous)} value={currency} placeholder="انتخاب ارز" options={currencies.map(row=>({value:row.code,label:`${row.name} · ${row.code}`}))} onChange={event=>{setCurrency(event.target.value);setSource(currencies.find(row=>row.code===event.target.value)?.default_rate_source??'');}} error={fieldErrors.currency}/>
    <TextField id="rate-create-effective_date" label="تاریخ اثر (شمسی)" disabled={Boolean(previous)} calendar ltr required value={date} onChange={event=>setDate(event.target.value)} error={fieldErrors.effective_date}/>
    <AmountField id="rate-create-rate_irr" label="نرخ تبدیل به ریال" required value={rate} onValueChange={setRate} error={fieldErrors.rate_irr}/>
    <TextField id="rate-create-source" label="منبع" required value={source} maxLength={120} onChange={event=>setSource(event.target.value)} error={fieldErrors.source}/>
    <TextAreaField id="rate-create-source_evidence" label="مدرک نرخ" required value={evidence} maxLength={500} onChange={event=>setEvidence(event.target.value)} error={fieldErrors.source_evidence}/>
    <TextAreaField id="rate-create-reason" label="علت نرخ دستی یا اصلاح" required={manual} value={reason} maxLength={500} onChange={event=>setReason(event.target.value)} error={fieldErrors.reason}/>
    <FormMessage>{formError}</FormMessage>
  </div></TreasuryEntry>;
}
