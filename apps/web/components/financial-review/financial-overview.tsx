'use client';

import { useState } from 'react';
import { ClipboardTextIcon } from '@phosphor-icons/react/dist/csr/ClipboardText';
import { Button, ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { FinanceWorkAction } from '@/components/finance-work/work-case-form';
import { FinanceRowActions } from '@/components/finance-work/finance-row-actions';
import { CashSummary, liquidityModules } from '@/components/treasury/liquidity-shared';
import { ReportTable } from '@/components/reports/standard-report-panel';
import { masterApi } from '@/lib/api/master-data';
import { financialReviewApi, type Cadence, type DecisionReadiness, type FinancialReview, type Margin } from '@/lib/api/financial-review';
import { amount, cadenceLabels, reviewLabel } from '@/lib/financial-review-format';
import { formatDate } from '@/lib/format';
import { errorMessage } from '@/lib/api/messages';
import { EvidenceLink, EvidenceRowActions } from './evidence-link';
import { FinancialCashChart } from './financial-cash-chart';

export function ReviewLimits({ limits }: { limits: string[] }) {
  const rows = [...new Set(limits)];
  return rows.length ? <ul className="space-y-1 rounded-control bg-warning-soft p-3 text-sm text-warning">{rows.map(limit=><li key={limit}>{reviewLabel(limit)}</li>)}</ul> : null;
}

export function ReadinessPanel({ readiness }: { readiness: DecisionReadiness }) {
  const { company, can } = useCompany();
  const id=company.company_id;
  const banks=useResource(can('bank_accounts','view')?`review-bank-names:${id}`:null,signal=>masterApi.list(id,'bank_account',signal));
  const cashboxes=useResource(can('cashboxes','view')?`review-cashbox-names:${id}`:null,signal=>masterApi.list(id,'cash_box',signal));
  const parties=useResource(can('counterparties','view')?`review-party-names:${id}`:null,signal=>masterApi.list(id,'counterparty',signal));
  const findingName=(row:DecisionReadiness['findings'][number])=>{
    if(row.kind==='cash_account')return [...(banks.data??[]),...(cashboxes.data??[])].find(record=>record.id===row.source_id)?.name;
    const party=new URLSearchParams(row.source_path?.split('?')[1]??'').get('counterparty_id');
    return parties.data?.find(record=>record.id===party)?.name;
  };
  return <Panel className="space-y-3">
    <div className="flex flex-wrap justify-between items-center gap-2"><PanelTitle>آمادگی داده‌ها</PanelTitle><Badge tone={readiness.coverage_limits.length || readiness.findings.some(row=>row.impact!=='verified_cash_basis') ? 'warning' : 'success'}>
      {readiness.coverage_limits.length || readiness.findings.some(row=>row.impact!=='verified_cash_basis') ? 'نیازمند بررسی' : 'پوشش موجود'}</Badge></div>
    <p className="text-sm text-muted">تاریخ مبنا {formatDate(readiness.as_of)} · وجه قابل استفاده {amount(readiness.usable_cash_irr)}</p>
    <ReviewLimits limits={readiness.coverage_limits}/>
    {<Table stickyFirstColumn caption="وضعیت شواهد تصمیم" emptyContent={<EmptyState icon={<ClipboardTextIcon size={40} weight="duotone"/>} title="ردیف شواهد جداگانه‌ای در دسترس نیست"/>}><THead><tr><TH>منبع و وضعیت</TH><TH>آخرین تأیید</TH><TH>مبلغ مرتبط</TH><TH>اثر بر نتیجه</TH><TH className="w-px"><span className="sr-only">بررسی</span></TH></tr></THead>
      <tbody>{readiness.findings.length ? readiness.findings.map((row,index)=><TR key={`${row.source_id}:${index}`}><TD className="min-w-36"><p>{findingName(row)??reviewLabel(row.kind)}</p>{row.kind==='open_invoice'&&<p className="text-xs text-muted">صورت‌حساب باز</p>}{!findingName(row)&&row.source_id&&<p className="text-xs text-muted break-all"><bdi>{row.source_id}</bdi></p>}<Badge tone={row.impact==='verified_cash_basis'?'success':'warning'}>{reviewLabel(row.status)}</Badge></TD>
        <TD>{row.verified_through?formatDate(row.verified_through):'نامشخص'}</TD><TD>{amount(row.relevant_amount_irr)}</TD><TD className="min-w-32">{reviewLabel(row.impact)}</TD><TD className="w-px whitespace-nowrap text-end"><EvidenceRowActions companyId={company.company_id} label={`عملیات ${findingName(row)??reviewLabel(row.kind)}، ${index+1}`} links={[{ path: row.source_path, sourceId: row.kind==='open_invoice'?row.source_id:undefined, label: "بررسی منبع" }]} /></TD></TR>) : null}</tbody></Table>}
  </Panel>;
}

export function ReadinessOnly({ asOf }: { asOf: string }) {
  const { company } = useCompany();
  const resource=useResource(`readiness:${company.company_id}:${asOf}`,signal=>financialReviewApi.readiness(company.company_id,asOf,signal));
  return resource.loading?<Panel><SkeletonRows/></Panel>:resource.error?<Panel><ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/></Panel>:resource.data?<ReadinessPanel readiness={resource.data}/>:null;
}

export function MarginSummary({ margin }: { margin: Margin }) {
  const { company }=useCompany();
  return <div className="space-y-3">
    <div className="grid gap-3 sm:grid-cols-3">{[['درآمد',margin.revenue_irr],['بهای تمام‌شدهٔ فروش',margin.cost_of_sales_irr],['سود ناخالص',margin.gross_profit_irr]].map(([label,value])=><div key={label} className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">{label}</p><p className="text-lg font-medium">{amount(value)}</p></div>)}</div>
    <ReviewLimits limits={margin.coverage_limits}/>
    {margin.drivers.length>0&&<Table caption="عوامل ثبت‌شدهٔ سود ناخالص"><THead><tr><TH>حساب</TH><TH>اثر بر سود</TH><TH className="w-px"><span className="sr-only">شواهد</span></TH></tr></THead><tbody>{margin.drivers.map(row=><TR key={row.account_id}><TD>{row.account_code} · {row.label}</TD><TD>{amount(row.contribution_irr)}</TD><TD className="w-px whitespace-nowrap text-end"><EvidenceRowActions companyId={company.company_id} label={`عملیات ${row.account_code} ${row.label}`} links={[{ path: row.evidence_path }]} /></TD></TR>)}</tbody></Table>}
  </div>;
}

export function FinancialOverview({ cadence, asOf }: { cadence: Cadence; asOf: string }) {
  const { company, can } = useCompany();
  const permitted=liquidityModules.every(module=>can(module,'view'));
  const resource=useResource(permitted?`financial-review:${company.company_id}:${cadence}:${asOf}`:null,signal=>financialReviewApi.review(company.company_id,cadence,asOf,signal));
  if(!permitted) return <><Panel><p className="text-sm text-warning">پوشش مالی نقدینگی در دامنهٔ دسترسی این عضو در دسترس نیست.</p></Panel><ReadinessOnly asOf={asOf}/></>;
  return resource.loading?<Panel><SkeletonRows/></Panel>:resource.error?<><Panel><ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/></Panel><ReadinessOnly asOf={asOf}/></>:resource.data?<ReviewContent key={`${resource.data.cadence}:${resource.data.cash.as_of}`} result={resource.data}/>:null;
}

function ReviewContent({ result }: { result: FinancialReview }) {
  const { company, can }=useCompany();
  const { data: periods }=useCompanyPeriod();
  const id=company.company_id, cash=result.cash, projection=cash.baseline;
  const [detail,setDetail]=useState(false);
  const fiscalYear=periods?.periods.find(row=>result.income&&row.start_date<=result.income.basis.end_date&&row.end_date>=result.income.basis.end_date)?.fiscal_year;
  return <>
    <CashSummary position={cash.opening}/>
    <Panel className="space-y-3"><div className="flex flex-wrap justify-between items-center gap-2"><PanelTitle>مرور {cadenceLabels[result.cadence]} نقدینگی</PanelTitle><ButtonLink href={`/companies/${id}/treasury/liquidity/forecast?as_of=${cash.as_of}`}>پیش‌بینی و سناریو‌ها</ButtonLink></div>
      <p className="text-xs text-muted">تاریخ مبنا {formatDate(cash.as_of)} · افق {cash.horizon_days.toLocaleString('fa-IR')} روز</p>
      <div className="grid gap-3 sm:grid-cols-3">{[['کسری حداقل عملیاتی',projection.first_floor_shortfall],['کسری وجه نقد',projection.first_negative_cash],['کمترین مانده',projection.lowest_balance]].map(([label,value])=>{const entry=value as typeof projection.lowest_balance;return <div key={String(label)} className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">{String(label)}</p><p className="text-lg font-medium">{entry?amount(entry.amount_irr):projection.closing_irr===null?'نامشخص':'—'}</p>{entry&&<p className="text-xs text-muted">{formatDate(entry.day)}</p>}</div>})}</div>
      <ReviewLimits limits={[...projection.coverage_limits,...result.unavailable_sources]}/>
      <div className="flex flex-wrap gap-2">{projection.first_floor_shortfall&&<FinanceWorkAction source={{kind:'cash_floor',as_of:cash.as_of}} label="پیگیری کسری حداقل"/>}{projection.first_negative_cash&&<FinanceWorkAction source={{kind:'negative_cash',as_of:cash.as_of}} label="پیگیری کسری وجه نقد"/>}<Button variant="secondary" onClick={()=>setDetail(true)}>روند روزانه</Button></div>
      <DialogPresence>{detail&&<Dialog open title="جزئیات پیش‌بینی نقدینگی" size="lg" onClose={()=>setDetail(false)}><FinancialCashChart forecast={cash}/></Dialog>}</DialogPresence>
      {projection.unknown_drivers.length>0&&<Table caption="جریان‌های دارای دادهٔ ناقص"><THead><tr><TH>مرجع</TH><TH>نوع</TH><TH>مبلغ</TH><TH>محدودیت</TH></tr></THead><tbody>{projection.unknown_drivers.map((row,i)=><TR key={i}><TD>{row.reference}</TD><TD>{reviewLabel(row.kind)}</TD><TD>{amount(row.amount_irr)}</TD><TD>{row.missing?reviewLabel(row.missing):'—'}</TD></TR>)}</tbody></Table>}
    </Panel>
    <ReadinessPanel readiness={result.readiness}/>
    {result.commercial&&<>
      {result.commercial.working_capital.length>0&&<Panel className="space-y-3"><PanelTitle>سرمایهٔ در گردش</PanelTitle><div className="grid gap-3 sm:grid-cols-3">{result.commercial.working_capital.map(row=><div key={row.key} className="rounded-control border border-border p-3 space-y-2"><p className="text-sm text-muted">{reviewLabel(row.key)}</p><p className="font-medium text-lg">{amount(row.amount_irr)}</p><p className="text-xs text-muted">{reviewLabel(row.basis)}</p><ReviewLimits limits={row.coverage_limits}/><EvidenceLink companyId={id} path={row.source_path}/></div>)}</div>
      {result.commercial.idle_stock_path&&<EvidenceLink companyId={id} path={result.commercial.idle_stock_path} label="تحلیل موجودی کم‌گردش"/>}</Panel>}
      {!!result.commercial.actions.length&&<Panel className="space-y-3"><PanelTitle>اقدامات پیشنهادی</PanelTitle><Table stickyFirstColumn caption="پیگیری جریان نقدی"><THead><tr><TH>اقدام</TH><TH>مبلغ مرتبط</TH><TH>تاریخ</TH><TH className="w-px"><span className="sr-only">مدرک</span></TH></tr></THead><tbody>{result.commercial.actions.map((row,index)=><TR key={index}><TD className="min-w-48">{row.action}</TD><TD>{amount(row.amount_irr)}</TD><TD>{row.expected_date?formatDate(row.expected_date):'نامشخص'}</TD><TD className="w-px whitespace-nowrap text-end"><EvidenceRowActions companyId={id} label={`عملیات ${row.action}`} links={[{ path: row.source_path }]} /></TD></TR>)}</tbody></Table></Panel>}
      {result.commercial.margin&&<Panel className="space-y-3"><PanelTitle>سود ناخالص و عوامل آن</PanelTitle><MarginSummary margin={result.commercial.margin}/></Panel>}
    </>}
    {result.income&&<Panel className="space-y-3"><PanelTitle>صورت سود و زیان دوره</PanelTitle><p className="text-xs text-muted">{formatDate(result.income.basis.start_date)} تا {formatDate(result.income.basis.end_date)}</p>{result.income.coverage.map(row=><p key={row.code} className="text-sm text-warning">{row.description}</p>)}<ReportTable report={result.income} journalPath={can('journals','view')?`/companies/${id}/journals`:undefined}/></Panel>}
    {result.monthly_controls&&<Panel className="space-y-3"><PanelTitle>کنترل‌های پایان ماه</PanelTitle>
      {result.monthly_controls.purchase_budget&&<div className="space-y-2"><h3 className="text-sm font-medium">بودجهٔ خرید · سال {result.monthly_controls.purchase_budget.fiscal_year.toLocaleString('fa-IR')}</h3><div className="grid sm:grid-cols-4 gap-3">{[['مصوب',result.monthly_controls.purchase_budget.approved_limit_irr],['مصرف',result.monthly_controls.purchase_budget.actual_irr],['تعهد',result.monthly_controls.purchase_budget.committed_irr],['قابل استفاده',result.monthly_controls.purchase_budget.available_irr]].map(([label,value])=><div className="rounded-control bg-canvas p-3" key={label}><p className="text-xs text-muted">{label}</p><p>{amount(value)}</p></div>)}</div><EvidenceLink companyId={id} path={result.monthly_controls.purchase_budget.source_path}/></div>}
      {result.monthly_controls.open_close_blockers===null?<p className="text-warning text-sm">پرونده‌های کنترل پایان دوره در دامنهٔ مجاز در دسترس نیستند.</p>:<Table caption="موانع باز بستن دوره" emptyContent={<EmptyState title="مانع بازی در کنترل پایان دوره ثبت نشده است." />}><THead><tr><TH>شرح</TH><TH>نسخه</TH><TH className="w-px"><span className="sr-only">پیگیری</span></TH></tr></THead><tbody>{!(result.monthly_controls.open_close_blockers.length===0) ? result.monthly_controls.open_close_blockers.map(row=><TR key={row.id}><TD>{row.description}</TD><TD>{row.version.toLocaleString('fa-IR')}</TD><TD className="w-px whitespace-nowrap text-end"><FinanceRowActions label={`عملیات ${row.description}`} work={{kind:'close_blocker',source_id:row.id}}
      actions={fiscalYear ? [{id:'closing',label:'پایان دوره',href:`/companies/${id}/settings/periods/${fiscalYear}`}] : []}/></TD></TR>) : null}</tbody></Table>}
    </Panel>}
  </>;
}
