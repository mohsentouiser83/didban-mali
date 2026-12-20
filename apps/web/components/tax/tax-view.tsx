'use client';
import { useState } from 'react';
import { PercentIcon } from '@phosphor-icons/react/dist/csr/Percent';
import { FileTextIcon } from '@phosphor-icons/react/dist/csr/FileText';
import { ArrowsLeftRightIcon } from '@phosphor-icons/react/dist/csr/ArrowsLeftRight';
import { Button,ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TH,TD,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import { taxApi } from '@/lib/api/tax';
import { errorMessage } from '@/lib/api/messages';
import { journalDateInput,journalDateToIso } from '@/lib/journal-format';
import { formatDate } from '@/lib/format';
import { money } from './tax-shared';

export function TaxView(){
  const {company:{company_id:id},can}=useCompany(),base=`/companies/${id}/tax`;
  return <><PageHeader icon={<PercentIcon size={24}/>} title="مالیات و صورت‌حساب الکترونیکی"/>
    <div className="grid gap-3 md:grid-cols-3">
      <Panel className="grid gap-3"><PanelTitle icon={<PercentIcon size={20}/>}>نرخ‌ها و معافیت‌ها</PanelTitle><p className="text-sm text-muted">قواعد مؤثر ارزش افزوده برای کالاهای خرید و فروش و نسخه‌های تأییدشده.</p><ButtonLink className="justify-self-start" href={`${base}/rates`}>قواعد ارزش افزوده</ButtonLink></Panel>
      {can('journals','view')&&(can('sales','view')||can('purchasing','view'))&&<Panel className="grid gap-3"><PanelTitle icon={<FileTextIcon size={20}/>}>صورتحساب‌های مالیاتی</PanelTitle><p className="text-sm text-muted">ثبت شواهد دریافتی، تطبیق فاکتور، وضعیت مشاهده‌شده و اختلاف اقلام.</p><ButtonLink className="justify-self-start" href={`${base}/fiscal-comparisons`}>تطبیق سامانه مؤدیان</ButtonLink></Panel>}
      {can('journals','view')&&can('reports','view')&&can('reconciliation','view')&&<Panel className="grid gap-3"><PanelTitle icon={<ArrowsLeftRightIcon size={20}/>}>تطبیق ارزش افزوده</PanelTitle><p className="text-sm text-muted">مقایسه مالیات مستند فاکتورها و برگشت‌ها با حساب‌های دفتر کل.</p><ButtonLink className="justify-self-start" href={`${base}/vat-reconciliation`}>مغایرت‌گیری ارزش افزوده</ButtonLink></Panel>}
    </div>
    <Panel className="flex flex-wrap gap-2 items-center">{can('periods', 'view')&&can('reports', 'view')&&can('tax', 'export')&&<ButtonLink href={`/companies/${id}/settings/periods`}>دفاتر تجاری و بسته پایان دوره</ButtonLink>}<span className="text-sm text-muted">تعاریف شرکت</span>{can('company_settings','view')&&<ButtonLink href={`/companies/${id}/settings/company`}>هویت مالیاتی شرکت</ButtonLink>}{can('company_settings','view')&&<ButtonLink href={`/companies/${id}/settings/tax-units`}>واحدهای مالیاتی</ButtonLink>}</Panel>
  </>;
}

const statuses={matched:'تطبیق‌شده',differences:'دارای اختلاف',no_activity:'فاقد گردش',incomplete:'پوشش ناقص'};
const controlLabels={input_vat:'مالیات خرید قابل بازیافت',output_vat:'مالیات فروش'};
export function VatReconciliationView(){
  const {company:{company_id:id},can,access}=useCompany();
  const [date,setDate]=useState(journalDateInput),[branch,setBranch]=useState('');
  const iso=journalDateToIso(date);
  const branches=useResource(can('branches','view')?`tax-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  const accounts=useResource(can('chart_of_accounts','view')?`tax-chart:${id}`:null,signal=>chartApi.accounts(id,{signal}));
  const report=useResource(iso?`vat-reconciliation:${id}:${iso}:${branch}`:null,signal=>taxApi.reconcile(id,iso!,branch,signal));
  return <><PageHeader icon={<ArrowsLeftRightIcon size={24}/>} title="تطبیق ارزش افزوده با دفتر کل"/>
    <Panel className="grid gap-3 sm:grid-cols-2"><TextField id="vat-reconcile-date" label="تا تاریخ (شمسی)" calendar ltr value={date} onChange={event=>setDate(event.target.value)} error={!iso?'تاریخ معتبر وارد کنید.':undefined}/><SelectField id="vat-reconcile-branch" label="شعبه" value={branch} options={[{value:'',label:'همه شعب مجاز'},...(branches.data??[]).filter(row=>access?.branch_scope==='all'||access?.branch_ids.includes(row.id)).map(row=>({value:row.id,label:row.name}))]} onChange={event=>setBranch(event.target.value)}/></Panel>
    <Panel className="grid gap-3">{report.loading?<SkeletonRows/>:report.error?<ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/>:report.data&&<><div className="flex flex-wrap items-center justify-between gap-2"><PanelTitle>حساب‌های کنترل ارزش افزوده</PanelTitle><Badge tone={report.data.status==='matched'?'success':report.data.status==='no_activity'?'neutral':'warning'}>{statuses[report.data.status]}</Badge></div><p className="text-sm text-muted">تا {formatDate(report.data.through_date)}</p>{access?.branch_scope==='selected'&&<p className="text-sm text-warning">پوشش محدود به شعب مجاز است.</p>}{report.data.status==='incomplete'&&<p className="text-sm text-warning">تعریف حساب‌های کنترل مالیات ناقص است.</p>}
    <Table stickyFirstColumn caption="مقایسه ارزش افزوده" className="[&_table]:min-w-[650px]"><THead><tr><TH>حساب کنترل</TH><TH>حساب‌های معین</TH><TH>مبنای فاکتور و برگشت</TH><TH>دفتر کل</TH><TH>اختلاف</TH></tr></THead><tbody>{report.data.controls.map(row=><TR key={row.role}><TD>{controlLabels[row.role]}</TD><TD>{row.account_ids.map(account=>{const found=accounts.data?.find(value=>value.id===account);return found?`${found.code} · ${found.title}`:'حساب ثبت‌شده';}).join('، ')||'—'}</TD><TD>{money(row.source_irr)}</TD><TD>{money(row.ledger_irr)}</TD><TD className={row.difference_irr!=='0'?'text-warning':''}>{money(row.difference_irr)}</TD></TR>)}</tbody></Table></>}</Panel>
  </>;
}
