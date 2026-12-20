'use client';

import { ChartLineUpIcon } from '@phosphor-icons/react/dist/csr/ChartLineUp';
import { useSearchParams } from 'next/navigation';
import { Button, ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { WorkflowLinks } from '@/components/ui/workflow-links';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SkeletonRows, ErrorState } from '@/components/ui/states';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { financialReviewApi, type Cadence, type Topic, type ComparisonQuery } from '@/lib/api/financial-review';
import { amount, explanationLabels, reviewLabel, topicLabels } from '@/lib/financial-review-format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatDate } from '@/lib/format';
import { errorMessage } from '@/lib/api/messages';
import { FinancialOverview, ReadinessOnly, ReviewLimits } from './financial-overview';
import { MarginAnalysis, ProfitabilityAnalysis } from './commercial-analysis';
import { CollectionsAnalysis, IdleStockAnalysis } from './working-capital-analysis';
import { DiscountScenario, ReplenishmentScenario } from './commercial-scenarios';
import { EvidenceLink } from './evidence-link';

type View = Cadence | 'readiness' | 'explanations' | 'margin' | 'margin-variance' | 'profitability' | 'collections-priority' | 'idle-stock' | 'replenishment' | 'discount';

function validIso(value: string | null) {
  return value && /^\d{4}-\d{2}-\d{2}$/.test(value) && journalDateToIso(journalDateInput(value)) === value ? value : null;
}

export function FinancialReviewView({initialView}: {initialView?: string}) {
  const {company,can}=useCompany(),id=company.company_id;
  const params=useSearchParams();

  const asOf = useReportDate('as_of');
  const commercial=company.profile==='commercial';
  const delivery=commercial&&['sales','inventory','journals','reports'].every(module=>can(module,'view'));
  const collections=['sales','settlements','counterparties','reports'].every(module=>can(module,'view'));
  const options:{value:View;label:string}[]=[
    {value:'daily',label:'مرور روزانه'},{value:'weekly',label:'مرور هفتگی نقدینگی'},{value:'monthly',label:'مرور ماهانه'},{value:'readiness',label:'آمادگی داده‌ها'},{value:'explanations',label:'توضیح مالی'},{value:'margin',label:'مقایسهٔ سود ناخالص'},
    ...(delivery?[{value:'margin-variance' as const,label:'تفکیک تغییرات فروش'},{value:'profitability' as const,label:'سودآوری تفکیکی'}]:[]),
    ...(collections?[{value:'collections-priority' as const,label:'اولویت وصول مطالبات'}]:[]),
    ...(commercial&&can('inventory','view')?[{value:'idle-stock' as const,label:'موجودی کم‌گردش'}]:[]),
    ...(commercial&&can('inventory','view')&&can('purchasing','view')?[{value:'replenishment' as const,label:'سناریوی تأمین کالا'}]:[]),
    ...(commercial&&can('sales','view')?[{value:'discount' as const,label:'سناریوی تخفیف فروش'}]:[]),
  ];
  const requested=initialView??params.get('view');
  const selected=options.find(option=>option.value===requested);
  const view=selected?.value;
  const path=`/companies/${id}/reports/financial-review`;
  const start=validIso(params.get('start_date')),end=validIso(params.get('end_date')),priorStart=validIso(params.get('comparison_start_date')),priorEnd=validIso(params.get('comparison_end_date'));
  const initialComparison:ComparisonQuery|undefined=start&&end&&priorStart&&priorEnd?{start_date:start,end_date:end,comparison_start_date:priorStart,comparison_end_date:priorEnd,...(params.get('branch_id')?{branch_id:params.get('branch_id')!}:{})}:undefined;
  const version=params.get('source_version')??undefined;
  const idleDays=params.get('idle_days')??undefined;
  const initialBranch=params.get('branch_id')??undefined;
  return <>
    <PageHeader icon={<ChartLineUpIcon size={24} weight="duotone"/>} title={selected?.label ?? 'تحلیل مالی'} actions={<>{requested&&<ButtonLink href={path}>فهرست تحلیل‌ها</ButtonLink>}<ButtonLink href={`/companies/${id}/finance-work`}>صف کار‌های مالی</ButtonLink></>}/>
    {!requested ? <div className="space-y-4">{[
      {label:'مرور و آمادگی مالی',views:['daily','weekly','monthly','readiness','explanations']},
      {label:'تحلیل عملکرد',views:['margin','margin-variance','profitability','collections-priority','idle-stock']},
      {label:'سناریوها',views:['replenishment','discount']},
    ].map(group=>{
      const links=options.filter(option=>group.views.includes(option.value)).map(option=>({href:`${path}/${option.value}?${new URLSearchParams({as_of:asOf})}`,label:option.label}));
      return links.length ? <Panel key={group.label} className="space-y-3"><PanelTitle>{group.label}</PanelTitle><WorkflowLinks label={group.label} links={links}/></Panel> : null;
    })}</div> : !selected ? <ErrorState message="این تحلیل در دسترس نیست."/> : <>
    {(view==='daily'||view==='weekly'||view==='monthly')&&<FinancialOverview cadence={view} asOf={asOf}/>}
    {view==='readiness'&&<ReadinessOnly asOf={asOf}/>}
    {view==='explanations'&&<ExplanationsView asOf={asOf}/>}
    {(view==='margin'||view==='margin-variance')&&<MarginAnalysis key={view} asOf={asOf} initial={initialComparison} initialVariance={view==='margin-variance'}/>}
    {view==='profitability'&&<ProfitabilityAnalysis asOf={asOf}/>}
    {view==='collections-priority'&&<CollectionsAnalysis key={`${asOf}:${version??''}`} asOf={asOf} initialVersion={version}/>}
    {view==='idle-stock'&&<IdleStockAnalysis key={`${asOf}:${version??''}:${idleDays??''}:${initialBranch??''}`} asOf={asOf} initialDays={idleDays} initialBranch={initialBranch} initialVersion={version}/>}
    {view==='replenishment'&&<ReplenishmentScenario asOf={asOf}/>}
    {view==='discount'&&<DiscountScenario/>}
    </>}
  </>;
}

function ExplanationsView({asOf}:{asOf:string}) {
  const {company,can}=useCompany(), id=company.company_id;
  const params=useSearchParams();
  const options=[{value:'margin',label:topicLabels.margin},
    ...(['treasury','reconciliation','bank_accounts','cashboxes','settlements','sales','purchasing','counterparties'].every(module=>can(module,'view'))?[{value:'cash',label:topicLabels.cash}]:[]),
    ...(['purchasing','settlements','counterparties'].every(module=>can(module,'view'))?[{value:'purchasing',label:topicLabels.purchasing}]:[]),
    ...(['sales','settlements','counterparties'].every(module=>can(module,'view'))?[{value:'collections',label:topicLabels.collections}]:[])];
  const topic=options.find(option=>option.value===params.get('topic'))?.value as Topic|undefined;
  const resource=useResource(topic?`financial-explanation:${id}:${topic}:${asOf}`:null,signal=>financialReviewApi.explain(id,topic!,asOf,signal));
  const row=resource.data;
  const projectedCloseDate=row?.facts.find(fact=>fact.key==='projected_close')?.day;
  const path=`/companies/${id}/reports/financial-review/explanations`;
  if(!topic)return <WorkflowLinks label="موضوع توضیح" links={options.map(option=>({href:`${path}?${new URLSearchParams({topic:option.value,as_of:asOf})}`,label:option.label}))}/>;
  return <Panel className="space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2"><PanelTitle>{topicLabels[topic]}</PanelTitle><ButtonLink href={`${path}?as_of=${asOf}`}>موضوعات توضیح مالی</ButtonLink></div>
    {resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row&&<>
      <div className="flex flex-wrap gap-2 justify-between items-center"><PanelTitle>{row.title}</PanelTitle><Badge tone={row.status==='available'?'success':'warning'}>{explanationLabels[row.status]??reviewLabel(row.status)}</Badge></div>
      <p className="text-sm text-muted">
        {row.topic==='cash' ? <>
          تاریخ مبنا {formatDate(row.as_of)}
          {row.start_date && <> · افق پیش‌بینی از {formatDate(row.start_date)}{projectedCloseDate && <> تا {formatDate(projectedCloseDate)}</>}</>}
        </> : <>{row.start_date?formatDate(row.start_date)+' تا ':''}{formatDate(row.as_of)}</>}
      </p>
      <p className="text-sm">{row.text}</p>
      <ReviewLimits limits={row.coverage_limits}/>
      {row.facts.length>0&&<Table stickyFirstColumn caption="شواهد و ارقام توضیح مالی"><THead><tr><TH>شاخص</TH><TH>مبلغ</TH><TH>محدودیت / تاریخ</TH><TH>مدرک</TH></tr></THead><tbody>{row.facts.map((fact,index)=><TR key={`${fact.key}:${index}`}><TD>{fact.label}</TD><TD>{amount(fact.amount_irr)}</TD><TD>{fact.day?formatDate(fact.day):'—'}{fact.reason&&<p className="text-xs text-muted">{reviewLabel(fact.reason)}</p>}</TD><TD><EvidenceLink companyId={id} path={fact.source_path} sourceId={fact.source_id}/></TD></TR>)}</tbody></Table>}
      <p className="text-xs text-muted wrap-anywhere"><bdi>{row.source_version}</bdi></p>
    </>}
  </Panel>;
}
