'use client';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { ChartPieSliceIcon } from '@phosphor-icons/react';
import { Button,ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { AmountField } from '@/components/ui/amount-field';
import { TextAreaField,TextField,FormMessage } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { Dialog,ConfirmDialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { ErrorState,EmptyState,SkeletonRows } from '@/components/ui/states';
import { Table,TH,TD,THead,TR } from '@/components/ui/table';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { accessApi } from '@/lib/api/access';
import { masterApi } from '@/lib/api/master-data';
import { budgetsApi,type BudgetScope,type BudgetVersion,type BudgetVariance,type OverrunPolicy } from '@/lib/api/budgets';
import { isApiError } from '@/lib/api/client';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { journalDateInput,journalDateToIso,latinDigits } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';

const policyLabels:{[key in OverrunPolicy]:string}={block:'مسدود کردن سفارش مازاد',allow_exception:'استثنا با تأیید مجاز'};
const amount=(value:string|null|undefined)=>value==null?'تعریف نشده':formatOrderAmount(value);

export function BudgetView(){
  const {company:{company_id:id},can,access}=useCompany(),{period,data:periods}=useCompanyPeriod(),toast=useToast();
  const params=useSearchParams();
  const [selectedYear,setYear]=useState<string|null>(params.get('fiscal_year')),[selectedBranch,setBranch]=useState<string|null>(params.get('branch_id')),[project,setProject]=useState(''),[center,setCenter]=useState(''),[scenario,setScenario]=useState(''),[date,setDate]=useState(()=>params.get('as_of')?journalDateInput(params.get('as_of')!):'');
  const [editing,setEditing]=useState(false),[approving,setApproving]=useState<BudgetVersion|null>(null),[viewing,setViewing]=useState<BudgetVersion|null>(null);
  const year=selectedYear??String(period?.fiscal_year??latinDigits(journalDateInput()).split('/')[0]);
  const branch=selectedBranch??(access?.branch_scope==='selected'?access.branch_ids[0]??'':'');
  const scope:BudgetScope={fiscal_year:Number(latinDigits(year)),branch_id:branch||null,project_id:project||null,cost_center_id:center||null};
  const validYear=/^\d{1,4}$/.test(latinDigits(year))&&scope.fiscal_year>0;
  const validScope=validYear&&(access?.branch_scope!=='selected'||!!branch);
  const iso=date?journalDateToIso(date):'';
  const scopeKey=`${id}:${scope.fiscal_year}:${branch}:${project}:${center}`;
  const branches=useResource(can('branches','view')?`budget-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  const projects=useResource(can('dimensions','view')?`budget-projects:${id}`:null,signal=>masterApi.list(id,'project',signal));
  const centers=useResource(can('dimensions','view')?`budget-centers:${id}`:null,signal=>masterApi.list(id,'cost_center',signal));
  const versions=useResource(validScope?`budget-versions:${scopeKey}`:null,async signal=>{try{return await budgetsApi.versions(id,scope,signal);}catch(error){if(isApiError(error)&&error.status===404)return [];throw error;}});
  const report=useResource(validScope&&iso!==null?(date||versions.data?.length)?`budget-variance:${scopeKey}:${scenario}:${iso}`:null:null,signal=>budgetsApi.variance(id,scope,scenario,iso??'',signal));
  const latest=versions.data?.[0],active=versions.data?.find(row=>row.approval);
  const form=useFormSubmit('budget-approve');
  const canEdit=validScope&&!versions.loading&&!versions.error&&can('budgets',latest?'edit':'create');
  const branchOptions=(branches.data??[]).filter(row=>access?.branch_scope==='all'||access?.branch_ids.includes(row.id)).map(row=>({value:row.id,label:row.name}));
  if(branch&&!branchOptions.some(row=>row.value===branch))branchOptions.push({value:branch,label:'شعبه انتخاب‌شده'});
  if(access?.branch_scope==='all')branchOptions.unshift({value:'',label:'بدون شعبه'});
  function resetComparison(){setScenario('');setDate('');}
  function refresh(){versions.reload();report.reload();}
  async function approve(){if(!approving)return;const result=await form.submit(()=>budgetsApi.approve(id,scope,approving));if(result){setApproving(null);refresh();toast.success('نسخه بودجه تأیید شد.');}}
  return <><PageHeader icon={<ChartPieSliceIcon size={24}/>} title="بودجه و تعهدات خرید" actions={<>{can('purchasing','view')&&<ButtonLink href={`/companies/${id}/purchases`}>سفارش‌های خرید</ButtonLink>}{can('budgets','import')&&<WorkbookImportButton kind="purchase-budgets" title="ورود سناریوی بودجه خرید" label="ورود بودجه از اکسل" onConfirmed={refresh}/>} {canEdit&&<Button onClick={()=>setEditing(true)}>{latest?'ثبت نسخه جدید':'تعریف بودجه'}</Button>}</>}/>
    <Panel className="grid gap-3"><PanelTitle>محدوده بودجه</PanelTitle><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {periods?.periods.length?<SelectField id="budget-year" label="سال مالی" value={year} options={periods.periods.map(row=>({value:String(row.fiscal_year),label:toPersianDigits(String(row.fiscal_year))}))} onChange={event=>{setYear(event.target.value);resetComparison();}}/>:<TextField id="budget-year" label="سال مالی" ltr value={year} onChange={event=>{setYear(event.target.value);resetComparison();}} error={!validYear?'سال معتبر وارد کنید.':undefined}/>}
      <SelectField id="budget-branch" label="شعبه" value={branch} placeholder={access?.branch_scope==='all'?undefined:'انتخاب شعبه'} options={branchOptions} onChange={event=>{setBranch(event.target.value);setProject('');setCenter('');resetComparison();}}/>
      <SelectField id="budget-project" label="پروژه" value={project} options={[{value:'',label:'همه پروژه‌های این شعبه'},...(projects.data??[]).filter(row=>!row.branch_id||row.branch_id===branch).map(row=>({value:row.id,label:row.name}))]} onChange={event=>{setProject(event.target.value);resetComparison();}}/>
      <SelectField id="budget-cost-center" label="مرکز هزینه" value={center} options={[{value:'',label:'همه مراکز هزینه این شعبه'},...(centers.data??[]).filter(row=>!row.branch_id||row.branch_id===branch).map(row=>({value:row.id,label:row.name}))]} onChange={event=>{setCenter(event.target.value);resetComparison();}}/>
    </div>{!!branches.error&&<FormMessage>{errorMessage(branches.error)}</FormMessage>}{!!projects.error&&<FormMessage>{errorMessage(projects.error)}</FormMessage>}{!!centers.error&&<FormMessage>{errorMessage(centers.error)}</FormMessage>}</Panel>
    <Panel className="grid gap-4"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>عملکرد، تعهد و مانده بودجه</PanelTitle><p className="text-sm text-muted">مبنای هزینه خالص رسیدهای سفارش سال مالی</p></div>
      <div className="grid gap-3 sm:grid-cols-2"><SelectField id="budget-scenario" label="سناریوی مقایسه" value={scenario} options={[{value:'',label:'بودجه مصوب جاری'},...(versions.data??[]).map(row=>({value:String(row.version),label:`نسخه ${toPersianDigits(String(row.version))} · ${row.approval?'تأییدشده':'سناریو'}`}))]} onChange={event=>{setScenario(event.target.value);setDate('');}}/><TextField id="budget-cutoff" label="تاریخ مبنا (شمسی، اختیاری)" ltr value={date} onChange={event=>{setDate(event.target.value);setScenario('');}} error={iso===null?'تاریخ معتبر وارد کنید.':undefined}/></div>
      {versions.loading||report.loading?<SkeletonRows/>:report.error?<ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/>:report.data?<VarianceSummary report={report.data}/>:!versions.error&&versions.data?.length===0?<EmptyState icon={<ChartPieSliceIcon size={32}/>} title="بودجه‌ای برای این محدوده تعریف نشده است" action={canEdit?<Button onClick={()=>setEditing(true)}>تعریف بودجه</Button>:undefined}/>:null}
    </Panel>
    <Panel className="grid gap-3"><PanelTitle>نسخه‌ها و تأیید بودجه</PanelTitle>{versions.loading?<SkeletonRows/>:versions.error?<ErrorState message={errorMessage(versions.error)} action={<Button onClick={versions.reload}>تلاش مجدد</Button>}/>:versions.data?.length?<Table stickyFirstColumn caption="نسخه‌های بودجه خرید" className="[&_table]:min-w-[700px]"><THead><tr><TH>نسخه</TH><TH>سقف بودجه</TH><TH>قاعده مازاد</TH><TH>وضعیت</TH><TH>مدرک</TH><TH>عملیات</TH></tr></THead><tbody>{versions.data.map(row=><TR key={row.version}><TD><Button variant="ghost" onClick={()=>setViewing(row)}>نسخه {toPersianDigits(String(row.version))}</Button></TD><TD>{amount(row.limit_irr)}</TD><TD>{policyLabels[row.overrun_policy]}</TD><TD><Badge tone={row.version===active?.version?'success':row.approval?'neutral':'warning'}>{row.version===active?.version?'مصوب جاری':row.approval?'مصوب پیشین':'سناریو'}</Badge></TD><TD>{row.evidence}</TD><TD>{!row.approval&&(!active||row.version>active.version)&&can('budgets','approve')&&<Button variant="secondary" onClick={()=>setApproving(row)}>تأیید نسخه</Button>}</TD></TR>)}</tbody></Table>:<p className="text-sm text-muted">نسخه‌ای ثبت نشده است.</p>}</Panel>
    {editing&&<BudgetRevisionDialog scope={scope} latest={latest} onClose={()=>setEditing(false)} onSaved={()=>{setEditing(false);refresh();toast.success('نسخه بودجه ذخیره شد.');}}/>}
    {viewing&&<Dialog open title={`نسخه ${toPersianDigits(String(viewing.version))} بودجه`} onClose={()=>setViewing(null)}><VersionDetails row={viewing}/></Dialog>}
    {approving&&<ConfirmDialog open title="تأیید نسخه بودجه خرید" description={<VersionDetails row={approving}/>} confirmLabel="تأیید بودجه" busy={form.busy} error={form.formError} onCancel={()=>{setApproving(null);form.clearErrors();}} onConfirm={approve}/>}
  </>;
}

function VersionDetails({row}:{row:BudgetVersion}){
  return <dl className="grid gap-3 sm:grid-cols-2">{[['نسخه',toPersianDigits(String(row.version))],['سقف بودجه',amount(row.limit_irr)],['قاعده مازاد',policyLabels[row.overrun_policy]],['مدرک',row.evidence],['تاریخ ایجاد',formatDate(row.created_at.slice(0,10))],['تاریخ تأیید',row.approval?formatDate(row.approval.approved_at.slice(0,10)):'—']].map(([label,value])=><div key={label} className="grid gap-1"><dt className="text-sm text-muted">{label}</dt><dd>{value}</dd></div>)}</dl>;
}

function VarianceSummary({report}:{report:BudgetVariance}){
  const remaining=report.approved_available_irr;
  return <div className="grid gap-3"><div className="grid gap-3 sm:grid-cols-3">{[['مصوب جاری',report.approved?.limit_irr],['عملکرد خالص',report.actual_irr],['تعهد باز',report.committed_irr],['مانده قابل تخصیص',remaining],['بهای رسیدهای خرید',report.receipts_irr],['بهای برگشت‌ها',report.returns_irr]].map(([label,value])=><div key={label} className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">{label}</p><p className={`mt-1 text-lg font-medium tabular-nums ${value?.startsWith('-')?'text-warning':''}`}>{amount(value)}</p></div>)}</div>
    {remaining?.startsWith('-')&&<p className="text-sm rounded-control bg-warning-soft text-warning p-3">عملکرد و تعهد از سقف مصوب بیشتر است.</p>}
    <Table caption="مقایسه مبنای بودجه و سناریو" className="[&_table]:min-w-[560px]"><THead><tr><TH>مبنا</TH><TH>سقف</TH><TH>مانده پس از عملکرد و تعهد</TH><TH>قاعده مازاد</TH></tr></THead><tbody>{([{label:'بودجه اولیه',version:report.original,available:report.original_available_irr},{label:'مصوب جاری',version:report.approved,available:report.approved_available_irr},{label:'سناریوی منتخب',version:report.scenario,available:report.scenario_available_irr}]).filter(row=>row.label!=='سناریوی منتخب'||row.version).map(row=><TR key={row.label}><TD>{row.label}{row.version&&<p className="text-xs text-muted">نسخه {toPersianDigits(String(row.version.version))}</p>}</TD><TD>{amount(row.version?.limit_irr)}</TD><TD>{amount(row.available)}</TD><TD>{row.version?policyLabels[row.version.overrun_policy]:'—'}</TD></TR>)}</tbody></Table>
  </div>;
}

function BudgetRevisionDialog({scope,latest,onClose,onSaved}:{scope:BudgetScope;latest?:BudgetVersion;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [limit,setLimit]=useState(latest?.limit_irr??''),[policy,setPolicy]=useState<OverrunPolicy>(latest?.overrun_policy??'block'),[evidence,setEvidence]=useState('');
  const form=useFormSubmit('budget-revise');
  async function save(){
    const errors:Record<string,string>={};
    if(!/^\d{1,24}$/.test(limit))errors.limit_irr='مبلغ ریالی معتبر وارد کنید.';
    if(!evidence.trim())errors.evidence='مدرک بودجه الزامی است.';
    if(Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>budgetsApi.revise(id,scope,{previous_version:latest?.version??0,limit_irr:limit,overrun_policy:policy,evidence}));if(result)onSaved();
  }
  return <Dialog open title={latest?'ثبت نسخه جدید بودجه خرید':'تعریف بودجه خرید'} onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ذخیره نسخه بودجه</Button>}><div className="grid gap-3">
    <AmountField id="budget-revise-limit_irr" label="سقف بودجه (ریال)" required value={limit} onValueChange={setLimit} error={form.fieldErrors.limit_irr}/>
    <SelectField id="budget-revise-overrun_policy" label="قاعده سفارش خارج از بودجه" value={policy} options={Object.entries(policyLabels).map(([value,label])=>({value,label}))} onChange={event=>setPolicy(event.target.value as OverrunPolicy)} error={form.fieldErrors.overrun_policy}/>
    <TextAreaField id="budget-revise-evidence" label="مدرک و مبنای نسخه" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={500} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage>
  </div></Dialog>;
}
