'use client';

import { useState } from 'react';
import { ArchiveBoxIcon } from '@phosphor-icons/react/dist/csr/BoxArrowDown';
import { ReceiptIcon } from '@phosphor-icons/react/dist/csr/Receipt';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { SkeletonRows, EmptyState, ErrorState } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { FinanceRowActions } from '@/components/finance-work/finance-row-actions';
import { financialReviewApi, type CollectionRow } from '@/lib/api/financial-review';
import type { Forecast } from '@/lib/api/liquidity';
import { masterApi } from '@/lib/api/master-data';
import { accessApi } from '@/lib/api/access';
import { amount, priorityLabels, reviewLabel } from '@/lib/financial-review-format';
import { formatDate } from '@/lib/format';
import { formatOrderQuantity } from '@/lib/trade-orders';
import { latinDigits } from '@/lib/journal-format';
import { errorMessage } from '@/lib/api/messages';
import { ReviewLimits } from './financial-overview';
import { FinancialCashChart } from './financial-cash-chart';
import { EvidenceRowActions } from './evidence-link';
import { ReviewExport } from './commercial-analysis';

export function IdleStockAnalysis({asOf,initialDays='30',initialBranch='',initialVersion}:{asOf:string;initialDays?:string;initialBranch?:string;initialVersion?:string}) {
  const {company,can,access}=useCompany();const id=company.company_id;
  const [daysInput,setDaysInput]=useState(initialDays);
  const [days,setDays]=useState(initialDays);
  const [branch,setBranch]=useState(initialBranch);
  const [page,setPage]=useState(0);
  const [version,setVersion]=useState<string|null>(initialVersion??null);
  const [error,setError]=useState('');
  const [editingDays,setEditingDays]=useState(false);
  const resource=useResource(`idle-stock:${id}:${asOf}:${days}:${branch}:${page}:${version??''}`,signal=>financialReviewApi.idleStock(id,{as_of:asOf,idle_days:days,offset:String(page*50),limit:'50',...(branch?{branch_id:branch}:{}),...(version?{source_version:version}:{})},signal));
  const items=useResource(can('items','view')?`review-items:${id}`:null,signal=>masterApi.list(id,'item',signal));
  const warehouses=useResource(can('warehouses','view')?`review-warehouses:${id}`:null,signal=>masterApi.list(id,'warehouse',signal));
  const branches=useResource(can('branches','view')?`review-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  const row=resource.data;
  const branchOptions=(branches.data??[]).filter(row=>access?.branch_scope==='all'||access?.branch_ids.includes(row.id)).map(row=>({id:row.id,label:`${row.code} · ${row.name}`}));
  const branchLabel=(id:string|null)=>id?branchOptions.find(row=>row.id===id)?.label??id:'بدون شعبه';
  function refresh(){setPage(0);setVersion(null);resource.reload();}
  return <>
    <DialogPresence>{editingDays&&<Dialog open title="مبنای موجودی کم‌گردش" onClose={()=>setEditingDays(false)}>
      <form className="grid gap-3" onSubmit={event=>{event.preventDefault();const normalized=latinDigits(daysInput);if(!/^\d+$/.test(normalized)||Number(normalized)<1){setError('تعداد روز معتبر وارد کنید.');return;}setError('');setDays(normalized);refresh();setEditingDays(false);}}>
        <TextField id="idle-days" label="حداقل روز بدون گردش فروش" ltr inputMode="numeric" required value={daysInput} onChange={event=>setDaysInput(event.target.value)} error={error}/>
        <Button type="submit">اعمال</Button>
      </form>
    </Dialog>}</DialogPresence>
    <Panel className="space-y-3"><div className="flex flex-wrap items-center justify-between gap-2"><PanelTitle>موجودی کم‌گردش</PanelTitle><div className="flex flex-wrap gap-2"><Button variant="secondary" onClick={()=>{setDaysInput(days);setError('');setEditingDays(true);}}>حداقل {Number(days).toLocaleString('fa-IR')} روز بدون فروش</Button></div></div>{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={refresh}>بازخوانی تحلیل</Button>}/>:row&&<>
      <p className="font-medium">ارزش ناخالص موجودی کم‌گردش {amount(row.gross_idle_stock_value_irr)}</p><p className="text-sm text-muted">{row.total_positions.toLocaleString('fa-IR')} موقعیت · مبنا {formatDate(row.as_of)}</p>
      <ReviewLimits limits={row.coverage_limits}/>
      {<Table stickyFirstColumn caption="اقلام کم‌گردش" actions={<ReviewExport path={row.export_path} version={row.source_version}/>} serverFilters={branchOptions.length||branch?{1:{value:branch?branchLabel(branch):'',options:[...new Set([...branchOptions.map(item=>item.label),...(branch?[branchLabel(branch)]:[])])],onChange:label=>{setBranch(branchOptions.find(item=>item.label===label)?.id??(branch&&label===branchLabel(branch)?branch:''));refresh();}}}:undefined} emptyContent={<EmptyState icon={<ArchiveBoxIcon size={40} weight="duotone"/>} title="موجودی کم‌گردشی یافت نشد"/>}><THead><tr><TH>کالا و انبار</TH><TH type="options">شعبه</TH><TH>مقدار</TH><TH>ارزش ناخالص</TH><TH>آخرین دریافت</TH><TH>آخرین فروش</TH><TH className="w-px"><span className="sr-only">مدرک</span></TH></tr></THead><tbody>{row.rows.length ? row.rows.map(({position:p,value_irr,evidence_path},index)=><TR key={index}><TD className="min-w-36"><p>{items.data?.find(item=>item.id===p.item_id)?.name??p.item_id}</p><p className="text-xs text-muted">{warehouses.data?.find(item=>item.id===p.warehouse_id)?.name??p.warehouse_id} · {reviewLabel(p.stock_state)}</p></TD><TD>{branchLabel(p.branch_id)}</TD><TD>{formatOrderQuantity(p.quantity)}</TD><TD>{amount(value_irr)}</TD><TD>{p.last_inbound_on?formatDate(p.last_inbound_on):'نامشخص'}</TD><TD>{p.last_sale_on?formatDate(p.last_sale_on):'نامشخص'}</TD><TD className="w-px whitespace-nowrap text-end"><EvidenceRowActions companyId={id} label={`عملیات ${items.data?.find(item=>item.id===p.item_id)?.name??p.item_id}`} links={[{ path: evidence_path, label: "کاردکس" }]} /></TD></TR>) : null}</tbody></Table>}
      {(page>0||row.total_positions>50)&&<div className="flex gap-2 items-center"><Button variant="secondary" disabled={!page} onClick={()=>{setVersion(row.source_version);setPage(page-1);}}>قبلی</Button><span>صفحهٔ {(page+1).toLocaleString('fa-IR')}</span><Button variant="secondary" disabled={(page+1)*50>=row.total_positions} onClick={()=>{setVersion(row.source_version);setPage(page+1);}}>بعدی</Button></div>}
    </>}</Panel>
  </>;
}

export function CollectionsAnalysis({asOf,initialVersion}:{asOf:string;initialVersion?:string}) {
  const {company,can}=useCompany();const id=company.company_id;
  const [page,setPage]=useState(0);
  const [version,setVersion]=useState<string|null>(initialVersion??null);
  const [scenario,setScenario]=useState<{row:CollectionRow; forecast:Forecast}>();
  const form=useFormSubmit('collection-scenario');
  const resource=useResource(`collections-review:${id}:${asOf}:${page}:${version??''}`,signal=>financialReviewApi.collections(id,asOf,page*50,version,signal));
  const review=resource.data;
  async function compare(row:CollectionRow) {
    if(!review)return;
    const value=await form.submit(()=>financialReviewApi.comparePromise(id,asOf,row.item.invoice_id,review.source_version));
    if(value)setScenario({row,forecast:value});
  }
  return <Panel className="space-y-3">
    {resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={()=>{setPage(0);setVersion(null);resource.reload();}}>بازخوانی تحلیل</Button>}/>:review&&<>
      <div className="flex flex-wrap justify-between gap-2"><PanelTitle>اولویت پیگیری وصول</PanelTitle></div>
      <p className="font-medium">ماندهٔ باز {amount(review.total_open_irr)} · {review.total.toLocaleString('fa-IR')} صورت‌حساب</p>
      {<Table stickyFirstColumn caption="اولویت‌های پیگیری مطالبات" actions={<ReviewExport path={review.export_path} version={review.source_version}/>} emptyContent={<EmptyState icon={<ReceiptIcon size={40} weight="duotone"/>} title="مطالبهٔ بازی برای پیگیری وجود ندارد"/>}><THead><tr><TH>مشتری و مرجع</TH><TH>اولویت</TH><TH>ماندهٔ باز</TH><TH>زمان مصوب / مورد انتظار</TH><TH>قول پرداخت</TH><TH className="w-px"><span className="sr-only">پیگیری</span></TH></tr></THead><tbody>{review.rows.length ? review.rows.map(row=><TR key={row.item.invoice_id}>
        <TD className="min-w-36"><p>{row.item.counterparty_name}</p>{row.item.order_id?<TableDataLink href={`/companies/${id}/sales/${row.item.order_id}/documents/invoice/${row.item.invoice_id}`}>{row.item.invoice_reference}</TableDataLink>:<p className="text-xs">{row.item.invoice_reference}</p>}</TD>
        <TD><Badge tone={row.priority==='overdue'||row.priority==='verify_elapsed_promise'?'warning':'neutral'}>{priorityLabels[row.priority]??reviewLabel(row.priority)}</Badge></TD>
        <TD>{amount(row.item.open_irr)}</TD><TD>{row.approved_timing.expected_date?formatDate(row.approved_timing.expected_date):'نامشخص'}{row.approved_timing.missing&&<p className="text-xs text-warning">{reviewLabel(row.approved_timing.missing)}</p>}</TD>
        <TD>{row.payment_evidence?.promised_on?<><p>{formatDate(row.payment_evidence.promised_on)}</p><p className="text-xs text-muted">{row.payment_evidence.promised_amount??'نامشخص'} <bdi>{row.payment_evidence.currency_code}</bdi></p></>:'—'}</TD>
        <TD className="w-px whitespace-nowrap text-end"><FinanceRowActions label={`عملیات ${row.item.invoice_reference}`}
          evidence={[{path:row.open_items_path, sourceId:row.item.invoice_id, label:'مانده'}, {path:row.credit_review_path, label:'اعتبار مشتری'},
            ...(row.payment_evidence?.promised_on ? [{path:row.payment_evidence.source_path, sourceId:row.item.invoice_id, label:'مدرک قول'}] : [])]}
          work={row.followup_source ?? undefined} workLabel="ثبت پیگیری" automation={can('reports','create') ? {kind:'invoice',invoice:row.item,direction:'receipt'} : undefined}
          actions={row.in_horizon_promise_scenario_inflow_irr!==null ? [{id:'compare', label:'مقایسهٔ قول پرداخت', busy:form.busy, onSelect:()=>void compare(row)}] : []} /></TD>
      </TR>) : null}</tbody></Table>}
      <FormMessage>{form.formError}</FormMessage>
      {(page>0||review.total>50)&&<div className="flex gap-2 items-center"><Button variant="secondary" disabled={!page} onClick={()=>{setVersion(review.source_version);setPage(page-1);}}>قبلی</Button><span>صفحهٔ {(page+1).toLocaleString('fa-IR')}</span><Button variant="secondary" disabled={(page+1)*50>=review.total} onClick={()=>{setVersion(review.source_version);setPage(page+1);}}>بعدی</Button></div>}
    </>}
    <DialogPresence>{scenario&&<Dialog open title="مقایسهٔ سناریوی وصول" size="lg" onClose={()=>setScenario(undefined)}><div className="space-y-3"><p className="text-sm">{scenario.row.item.counterparty_name} · {scenario.row.item.invoice_reference} · قول پرداخت {scenario.row.payment_evidence?.promised_on?formatDate(scenario.row.payment_evidence.promised_on):'نامشخص'}</p><Table caption="اثر سناریو بر نقدینگی"><THead><tr><TH>سناریو</TH><TH>تغییر ماندهٔ پایان افق</TH><TH>تغییر کمترین مانده</TH></tr></THead><tbody>{scenario.forecast.scenarios.map(row=><TR key={row.name}><TD>{row.name}</TD><TD>{amount(row.closing_change_irr)}</TD><TD>{amount(row.lowest_balance_change_irr)}</TD></TR>)}</tbody></Table><ReviewLimits limits={[...scenario.forecast.baseline.coverage_limits,...scenario.forecast.unavailable_sources]}/><FinancialCashChart forecast={scenario.forecast}/></div></Dialog>}</DialogPresence>
  </Panel>;
}
