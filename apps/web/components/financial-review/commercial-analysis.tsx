'use client';

import { TableDownloadMenu } from '@/components/ui/workbook-export-link';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { TextField, FormMessage } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { RowActions } from '@/components/ui/row-actions';
import { SkeletonRows, ErrorState, EmptyState } from '@/components/ui/states';
import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { apiRequest } from '@/lib/api/client';
import { financialReviewApi, type ComparisonQuery, type PeriodQuery, type MarginVariance, type MarginEvidence, type ProfitabilityEvidence, type ProfitabilityBy, type EvidenceMovement } from '@/lib/api/financial-review';
import { amount, effectLabels, exportHref, reviewLabel } from '@/lib/financial-review-format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatDate } from '@/lib/format';
import { formatOrderQuantity } from '@/lib/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { EvidenceLink, EvidenceRowActions } from './evidence-link';
import { ReviewLimits } from './financial-overview';

function shiftDate(value: string, days: number) {
  const date = new Date(`${value}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate()+days);
  return date.toISOString().slice(0,10);
}
function defaultPeriod(asOf: string): ComparisonQuery {
  const start = shiftDate(asOf,-29);
  return { start_date:start,end_date:asOf,comparison_start_date:shiftDate(start,-30),comparison_end_date:shiftDate(start,-1) };
}

function PeriodForm({ initial, comparison, onApply, children }: { initial: ComparisonQuery; comparison: boolean; onApply: (query: ComparisonQuery)=>void; children?: React.ReactNode }) {
  const {company,can,access}=useCompany();
  const [start,setStart]=useState(journalDateInput(initial.start_date));
  const [end,setEnd]=useState(journalDateInput(initial.end_date));
  const [priorStart,setPriorStart]=useState(journalDateInput(initial.comparison_start_date));
  const [priorEnd,setPriorEnd]=useState(journalDateInput(initial.comparison_end_date));
  const [branch,setBranch]=useState(initial.branch_id??'');
  const [error,setError]=useState('');
  const branches=useResource(can('branches','view')?`review-branches:${company.company_id}`:null,signal=>accessApi.listBranches(company.company_id,{signal}));
  return <Panel><form className="space-y-3" onSubmit={event=>{
    event.preventDefault();
    const from=journalDateToIso(start),to=journalDateToIso(end),previousFrom=journalDateToIso(priorStart),previousTo=journalDateToIso(priorEnd);
    if(!from||!to||from>to||(comparison&&(!previousFrom||!previousTo||previousFrom>previousTo))){setError('بازه‌های معتبر وارد کنید.');return;}
    setError(''); onApply({start_date:from,end_date:to,comparison_start_date:previousFrom??initial.comparison_start_date,comparison_end_date:previousTo??initial.comparison_end_date,...(branch?{branch_id:branch}:{})});
  }}>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <TextField id="analysis-start" label="از تاریخ جاری (شمسی)" calendar ltr required value={start} onChange={e=>setStart(e.target.value)}/>
      <TextField id="analysis-end" label="تا تاریخ جاری (شمسی)" calendar ltr required value={end} onChange={e=>setEnd(e.target.value)}/>
      {comparison&&<><TextField id="analysis-prior-start" label="از تاریخ مقایسه (شمسی)" calendar ltr required value={priorStart} onChange={e=>setPriorStart(e.target.value)}/>
      <TextField id="analysis-prior-end" label="تا تاریخ مقایسه (شمسی)" calendar ltr required value={priorEnd} onChange={e=>setPriorEnd(e.target.value)}/></>}
    </div>
    <div className="flex flex-wrap gap-3 items-end">
      {can('branches','view')&&<SelectField id="analysis-branch" label="شعبه" value={branch} options={[{value:'',label:'همهٔ شعب مجاز'},...(branches.data??[]).filter(row=>access?.branch_scope==='all'||access?.branch_ids.includes(row.id)).map(row=>({value:row.id,label:row.name}))]} onChange={e=>setBranch(e.target.value)}/>}
      {children}<Button type="submit">اعمال بازه</Button>
    </div>
    <FormMessage>{error}</FormMessage>
  </form></Panel>;
}

export function ReviewExport({ path, version }: { path: string; version:string }) {
  const { company, can }=useCompany();
  if(!can('reports','export'))return null;
  return <TableDownloadMenu label="تحلیل" options={(['xlsx','pdf'] as const).map(format => ({ format, href: exportHref(company.company_id,path,version,format) }))}/>;
}

export function MarginAnalysis({ asOf, initial, initialVariance=false }: { asOf:string; initial?:ComparisonQuery; initialVariance?:boolean }) {
  const {company,can}=useCompany(); const id=company.company_id;
  const [query,setQuery]=useState(initial??defaultPeriod(asOf));
  const [variance,setVariance]=useState(initialVariance);
  const supported=company.profile==='commercial'&&['sales','inventory','journals','reports'].every(module=>can(module,'view'));
  const baseline=useResource(`margin:${id}:${JSON.stringify(query)}`,signal=>financialReviewApi.margin(id,query,signal));
  const detail=useResource(supported&&variance?`margin-variance:${id}:${JSON.stringify(query)}`:null,signal=>financialReviewApi.variance(id,query,signal));
  return <>
    <PeriodForm initial={query} comparison onApply={setQuery}/>
    {baseline.loading?<Panel><SkeletonRows/></Panel>:baseline.error?<Panel><ErrorState message={errorMessage(baseline.error)} action={<Button onClick={baseline.reload}>تلاش مجدد</Button>}/></Panel>:baseline.data&&<Panel className="space-y-3">
      <div className="flex flex-wrap justify-between gap-2"><PanelTitle>مقایسهٔ سود ناخالص دفتر کل</PanelTitle>{supported&&<Button variant="secondary" onClick={()=>setVariance(value=>!value)}>{variance?'بستن تفکیک فروش':'تفکیک تغییرات فروش'}</Button>}</div>
      <ReviewLimits limits={baseline.data.coverage_limits}/>
      <Table caption="مقایسهٔ عوامل سود"><THead><tr><TH>شاخص</TH><TH>بازهٔ مقایسه</TH><TH>بازهٔ جاری</TH><TH>تغییر</TH></tr></THead><tbody>{[['درآمد',baseline.data.comparison.margin.revenue_irr,baseline.data.current.margin.revenue_irr,baseline.data.revenue_change_irr],['بهای فروش',baseline.data.comparison.margin.cost_of_sales_irr,baseline.data.current.margin.cost_of_sales_irr,baseline.data.cost_of_sales_change_irr],['سود ناخالص',baseline.data.comparison.margin.gross_profit_irr,baseline.data.current.margin.gross_profit_irr,baseline.data.gross_profit_change_irr]].map(([label,prior,current,change])=><TR key={label}><TD>{label}</TD><TD>{amount(prior)}</TD><TD>{amount(current)}</TD><TD>{amount(change)}</TD></TR>)}</tbody></Table>
      <div className="flex flex-wrap gap-2"><EvidenceLink companyId={id} path={baseline.data.current.source_path} label="مدرک بازهٔ جاری"/><EvidenceLink companyId={id} path={baseline.data.comparison.source_path} label="مدرک بازهٔ مقایسه"/></div>
      {baseline.data.changes.length>0&&<Table stickyFirstColumn caption="اثر تغییر حساب‌ها"><THead><tr><TH>حساب</TH><TH>اثر بر سود</TH><TH className="w-px"><span className="sr-only">شواهد</span></TH></tr></THead><tbody>{baseline.data.changes.map(row=><TR key={row.account_id}><TD>{row.account_code} · {row.label}</TD><TD>{amount(row.contribution_irr)}</TD><TD className="w-px whitespace-nowrap text-end"><EvidenceRowActions companyId={id} label={`عملیات ${row.account_code} ${row.label}`} links={[{ path: row.current_evidence, label: "جاری" }, { path: row.comparison_evidence, label: "مقایسه" }]} /></TD></TR>)}</tbody></Table>}
    </Panel>}
    {supported&&variance&&(detail.loading?<Panel><SkeletonRows/></Panel>:detail.error?<Panel><ErrorState message={errorMessage(detail.error)} action={<Button onClick={detail.reload}>تلاش مجدد</Button>}/></Panel>:detail.data&&<VarianceResult result={detail.data}/>)}
  </>;
}

function VarianceResult({ result }: { result: MarginVariance }) {
  const [evidence,setEvidence]=useState<string>();
  const open=(period:'current'|'comparison',item?:{item_id:string;unit:string})=>{const [path,query]=result.evidence_path.split('?',2);const params=new URLSearchParams(query);params.set('period',period);if(item){params.set('item_id',item.item_id);params.set('unit',item.unit);}setEvidence(`${path}?${params}`);};
  return <Panel className="space-y-3">
    <div className="flex flex-wrap justify-between gap-2"><PanelTitle>تفکیک تغییر سود فروش</PanelTitle></div>
    <ReviewLimits limits={result.coverage_limits}/>
    <div className="grid gap-3 sm:grid-cols-3">{Object.entries(effectLabels).map(([key,label])=><div key={key} className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">{label}</p><p className="font-medium">{amount(result.delivery_effects_irr?.[key as keyof typeof effectLabels]??null)}</p></div>)}</div>
    <Table caption="تطبیق اثر‌ها با دفتر کل"><THead><tr><TH>عامل</TH><TH>تغییر</TH></tr></THead><tbody>{[['حاشیهٔ سود تحویل',result.delivery_margin_change_irr],['تخفیف‌های ثبت‌شده',result.booked_discount_change_irr],['برگشت فروش',result.sales_return_change_irr],['اصلاح بهای خرید',result.late_purchase_cost_change_irr],['سایر تغییرات دفتر',result.other_ledger_change_irr],['تغییر سود ناخالص دفتر',result.ledger_margin_change_irr]].map(([label,value])=><TR key={label}><TD>{label}</TD><TD>{amount(value)}</TD></TR>)}</tbody></Table>
    <div className="flex flex-wrap gap-2"><Button variant="secondary" onClick={()=>open('current')}>شواهد جاری</Button><Button variant="secondary" onClick={()=>open('comparison')}>شواهد مقایسه</Button></div>
    {<Table stickyFirstColumn caption="تغییر سود بر اساس کالا" actions={<ReviewExport path={result.export_path} version={result.source_version}/>} emptyContent={<EmptyState icon={<ChartBarIcon size={40} weight="duotone"/>} title="ردیف قابل مقایسه‌ای ثبت نشده است"/>}><THead><tr><TH>کالا</TH><TH>مقدار مقایسه</TH><TH>مقدار جاری</TH><TH>تغییر سود</TH>{Object.values(effectLabels).map(label=><TH key={label}>{label}</TH>)}<TH className="w-px"><span className="sr-only">شواهد</span></TH></tr></THead><tbody>{result.items.length ? result.items.map(row=><TR key={`${row.item_id}:${row.unit}`}><TD className="min-w-36">{row.item_name}<p className="text-xs text-muted">{reviewLabel(row.state)} · {row.unit}</p></TD><TD>{formatOrderQuantity(row.comparison_quantity)}</TD><TD>{formatOrderQuantity(row.current_quantity)}</TD><TD>{amount(row.margin_change_irr)}</TD>{Object.keys(effectLabels).map(key=><TD key={key}>{amount(row.effects[key as keyof typeof effectLabels]?.irr??null)}</TD>)}<TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.item_name}`} actions={[{ id: 'current-evidence', label: "جاری", onSelect: ()=>open('current',row) }, { id: 'comparison-evidence', label: "مقایسه", onSelect: ()=>open('comparison',row) }]}/></TD></TR>) : null}</tbody></Table>}
    <DialogPresence>{evidence&&<MovementEvidenceDialog path={evidence} type="margin" onClose={()=>setEvidence(undefined)}/>}</DialogPresence>
  </Panel>;
}

export function ProfitabilityAnalysis({ asOf }: { asOf:string }) {
  const {company,can}=useCompany(); const id=company.company_id;
  const [period,setPeriod]=useState<ComparisonQuery>(()=>defaultPeriod(asOf));
  const [by,setBy]=useState<ProfitabilityBy>('item');
  const [evidence,setEvidence]=useState<string>();
  const query:PeriodQuery={start_date:period.start_date,end_date:period.end_date,...(period.branch_id?{branch_id:period.branch_id}:{})};
  const resource=useResource(`profitability:${id}:${by}:${JSON.stringify(query)}`,signal=>financialReviewApi.profitability(id,by,query,signal));
  const row=resource.data;
  return <>
    <PeriodForm initial={period} comparison={false} onApply={setPeriod}>
      <SelectField id="profitability-group" label="گروه‌بندی" value={by} options={[{value:'item',label:'کالا'},...(can('counterparties','view')?[{value:'customer',label:'مشتری'}]:[]),...(can('dimensions','view')?[{value:'channel',label:'کانال فروش'}]:[])]} onChange={e=>setBy(e.target.value as ProfitabilityBy)}/>
    </PeriodForm>
    {resource.loading?<Panel><SkeletonRows/></Panel>:resource.error?<Panel><ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/></Panel>:row&&<Panel className="space-y-3">
      <div className="flex flex-wrap justify-between gap-2"><PanelTitle>سودآوری تفکیکی</PanelTitle></div>
      <ReviewLimits limits={row.coverage_limits}/><div className="grid gap-3 sm:grid-cols-2"><div className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">سود تخصیص‌یافته</p><p>{amount(row.allocated_margin_irr)}</p></div><div className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">اثر تخصیص‌نیافتهٔ دفتر کل</p><p>{amount(row.unallocated_ledger_irr)}</p></div></div>
      {<Table stickyFirstColumn caption="گروه‌های سودآوری" actions={<ReviewExport path={row.export_path} version={row.source_version}/>} emptyContent={<EmptyState icon={<ChartBarIcon size={40} weight="duotone"/>} title="گروه سودآوری در بازه ثبت نشده است"/>}><THead><tr><TH>گروه</TH><TH>درآمد خالص</TH><TH>بهای خالص</TH><TH>سود ناخالص</TH>{by==='customer'&&<TH>مطالبات باز / معوق</TH>}<TH className="w-px"><span className="sr-only">شواهد</span></TH></tr></THead><tbody>{row.groups.length ? row.groups.map(group=><TR key={group.id??'unassigned'}><TD>{group.name}</TD><TD>{amount(group.net_revenue_irr)}</TD><TD>{amount(group.net_cost_irr)}</TD><TD>{amount(group.gross_profit_irr)}</TD>{by==='customer'&&<TD>{group.collection?<>{amount(group.collection.open_irr)}<p className="text-xs text-muted">{amount(group.collection.overdue_irr)} معوق</p></>:'نامشخص'}</TD>}<TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${group.name}`} actions={[{ id: 'details', label: "جزئیات", onSelect: ()=>setEvidence(group.evidence_path) }]}/></TD></TR>) : null}</tbody></Table>}
    </Panel>}
    <DialogPresence>{evidence&&<MovementEvidenceDialog path={evidence} type="profitability" onClose={()=>setEvidence(undefined)}/>}</DialogPresence>
  </>;
}

function MovementEvidenceDialog({ path,type,onClose }: {path:string;type:'margin'|'profitability';onClose:()=>void}) {
  const {company}=useCompany();const id=company.company_id;
  const [page,setPage]=useState(0);
  const resource=useResource(`movement-evidence:${path}:${page}`,signal=>{const [base,query]=path.split('?',2);const params=new URLSearchParams(query);params.set('offset',String(page*50));params.set('limit','50');return apiRequest<MarginEvidence|ProfitabilityEvidence>(`${base}?${params}`,{signal});});
  const result=resource.data;
  const total=result?Math.max(result.total,'open_invoice_total'in result?result.open_invoice_total:0):0;
  return <Dialog open title={type === 'margin' ? 'شواهد تغییر سود' : 'شواهد سودآوری'} size="lg" onClose={onClose}>
    <div className="space-y-3">{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:result&&<>
      {<Table stickyFirstColumn caption="مدارک مبنای تحلیل" emptyContent={<EmptyState title="مدرکی در این صفحه ثبت نشده است." />}><THead><tr><TH>شرح</TH><TH>درآمد / اثر</TH><TH>بها</TH><TH>منبع</TH></tr></THead><tbody>{result.rows.length ? result.rows.map((row,index)=><MovementEvidenceRow key={index} row={row} companyId={id}/>) : null}</tbody></Table>}
      {'open_invoices'in result&&result.open_invoice_total>0&&<><PanelTitle>صورت‌حساب‌های باز مشتری</PanelTitle><Table caption="مانده‌های باز"><THead><tr><TH>صورت‌حساب</TH><TH>سررسید</TH><TH>مانده</TH></tr></THead><tbody>{result.open_invoices.map(row=><TR key={row.invoice_id}><TD>{row.order_id?<TableDataLink href={`/companies/${id}/sales/${row.order_id}/documents/invoice/${row.invoice_id}`}>{row.invoice_reference}</TableDataLink>:row.invoice_reference}</TD><TD>{row.due_date?formatDate(row.due_date):'نامشخص'}</TD><TD>{amount(row.open_irr)}</TD></TR>)}</tbody></Table></>}
      {(page>0||total>50)&&<div className="flex items-center gap-2"><Button variant="secondary" disabled={!page} onClick={()=>setPage(page-1)}>قبلی</Button><span>صفحهٔ {(page+1).toLocaleString('fa-IR')}</span><Button variant="secondary" disabled={(page+1)*50>=total} onClick={()=>setPage(page+1)}>بعدی</Button></div>}
      <p className="text-xs text-muted wrap-anywhere"><bdi>{result.source_version}</bdi></p>
    </>}</div>
  </Dialog>;
}

function MovementEvidenceRow({row,companyId}:{row:EvidenceMovement;companyId:string}) {
  if(row.kind==='delivery')return <TR><TD>{row.item_name} · {formatDate(row.document_date)}<p className="text-xs text-muted">{formatOrderQuantity(row.quantity)} {row.unit}</p></TD><TD>{amount(row.revenue_irr)}</TD><TD>{amount(row.cost_irr)}</TD><TD className="w-px whitespace-nowrap text-end"><EvidenceRowActions companyId={companyId} label={`عملیات ${row.item_name} ${formatDate(row.document_date)}`} links={[{ path: row.document_path, label: "تحویل" }, { path: row.cost_path, label: "بهای ثبت‌شده" }]} actions={[{ id: 'document-0', label: "سند", href: `/companies/${companyId}/journals/${row.journal_id}?version=${row.journal_version}` }]} /></TD></TR>;
  if('revenue_change_irr'in row)return <TR><TD>{row.item_name} · برگشت فروش</TD><TD>{amount(row.revenue_change_irr)}</TD><TD>{amount(row.cost_change_irr)}</TD><TD className="w-px whitespace-nowrap text-end"><EvidenceRowActions companyId={companyId} label={`عملیات برگشت فروش ${row.item_name}`} links={[{ path: row.evidence_path }]} /></TD></TR>;
  return <TR><TD>{reviewLabel(row.kind)} · {formatDate(row.document_date)}</TD><TD>{amount(row.amount_irr)}</TD><TD>—</TD><TD className="w-px whitespace-nowrap text-end"><EvidenceRowActions companyId={companyId} label={`عملیات ${reviewLabel(row.kind)} ${formatDate(row.document_date)}`} links={[{ path: row.evidence_path }]} /></TD></TR>;
}
