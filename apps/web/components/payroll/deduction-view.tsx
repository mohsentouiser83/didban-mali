'use client';
import { CalendarMarkIcon as CalendarDotsIcon } from '@solar-icons/react/line-duotone/calendar-mark';
import { HourglassIcon } from '@solar-icons/react/line-duotone/hourglass';
import { VerifiedCheckIcon as SealCheckIcon } from '@solar-icons/react/line-duotone/verified-check';
import { LayersIcon as StackIcon } from '@solar-icons/react/line-duotone/layers';
import { DetailActions, detailIcon } from '@/components/ui/detail';
import { TableDownloadMenu } from '@/components/ui/workbook-export-link';
import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { DialogPresence, ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { DetailField, FormMessage } from '@/components/ui/field';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { accessApi } from '@/lib/api/access';
import { payrollApi,type DeductionKind,type DeductionSnapshot } from '@/lib/api/payroll';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,formatDateTime,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { RemittanceDialog } from './remittance-dialog';
import { PayrollPeriodFields,usePayrollPeriod } from './payroll-shared';

const labels:Record<string,string>={gross_irr:'ناخالص حقوق',employee_insurance_irr:'بیمه سهم کارکنان',employer_insurance_irr:'بیمه سهم کارفرما',payroll_tax_irr:'مالیات حقوق',liability_irr:'بدهی ثبت‌شده'};
function DeductionTable({snapshot,actions}:{snapshot:DeductionSnapshot;actions?:React.ReactNode}){
  const {company:{company_id:id}}=useCompany();
  const columns=Object.keys(snapshot.totals);
  return <div className="grid gap-3"><p className="text-sm text-muted">{formatDate(snapshot.start_date)} تا {formatDate(snapshot.end_date)}</p>
    {snapshot.pending_slip_ids.length>0&&<p className="rounded-control bg-warning-soft p-3 text-warning text-sm">{toPersianDigits(String(snapshot.pending_slip_ids.length))} فیش در انتظار ثبت قطعی است.</p>}
    {snapshot.rows.length>0&&<div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{columns.map(key=><div key={key} className="rounded-control border border-border bg-surface p-3"><p className="text-sm text-muted">{labels[key]??key}</p><p className="font-medium">{formatOrderAmount(snapshot.totals[key])}</p></div>)}</div>}
    <Table caption="اقلام فهرست کسورات" actions={actions} searchScope="all" emptyContent={<EmptyState icon={<FileTextIcon size={40}/>} title="فیش ثبت قطعی برای این محدوده یافت نشد"/>} className="[&_table]:min-w-[700px]"><THead><tr><TH>کارمند و کد</TH>{columns.map(key=><TH key={key}>{labels[key]??key}</TH>)}<TH>سند و نسخه</TH></tr></THead><tbody>{snapshot.rows.map(row=><TR key={row.journal_id} detail={`/companies/${id}/journals/${row.journal_id}`}><TD>{row.employee_name}<p className="text-xs text-muted"><bdi>{row.employee_code}</bdi></p></TD>{columns.map(key=><TD key={key}>{formatOrderAmount(String(row[key]??'0'))}</TD>)}<TD><TableDataLink href={`/companies/${id}/journals/${row.journal_id}`}>مشاهده نسخه {toPersianDigits(String(row.journal_version))}</TableDataLink></TD></TR>)}</tbody></Table>
  </div>;
}

export function DeductionView({kind = 'insurance'}: {kind?: DeductionKind}){
  const {year}=useCompanyPeriod();
  return <DeductionPeriod key={year ?? "unselected"} kind={kind}/>;
}

function DeductionPeriod({kind}: {kind: DeductionKind}){
  const {company:{company_id:id}}=useCompany();
  const period=usePayrollPeriod();
  const [previewing,setPreviewing]=useState(false);
  const history=useResource(period.valid?`payroll-deduction-summaries:${id}:${period.numericYear}:${kind}`:null,
    signal=>payrollApi.deductionSummaries(id,period.numericYear,kind,signal));
  return <>
    <PageHeader icon={<FileTextIcon size={24}/>} title={kind==='insurance'?'فهرست بیمه حقوق':'فهرست مالیات حقوق'}
      actions={<Button onClick={()=>setPreviewing(true)}>تهیه فهرست</Button>}/>
    <Panel>
      <Table stickyFirstColumn caption="سوابق کسورات حقوق"
        statistics={{ loading: history.loading, error: history.error, metrics: [
          { label: 'تعداد نسخه‌ها', kind: 'count', icon: StackIcon },
          { label: 'تأیید‌شده', kind: 'count', icon: SealCheckIcon, group: 'approved' },
          { label: 'در انتظار تأیید', kind: 'count', icon: HourglassIcon, group: 'pending' },
          { label: 'ماه‌های پوشش‌داده‌شده', kind: 'distinct', icon: CalendarDotsIcon, by: 'month' },
        ] }} searchScope="all" emptyContent={history.loading?<SkeletonRows/>:history.error?<ErrorState message={errorMessage(history.error)} action={<Button onClick={history.reload}>تلاش مجدد</Button>}/>:<EmptyState icon={<FileTextIcon size={40}/>} title="فهرستی در این سال مالی ذخیره نشده است"/>}>
        <THead><tr><TH type="options">ماه دوره مالی</TH><TH type="options">شعبه</TH><TH>زمان ایجاد</TH><TH type="amount">بدهی ثبت‌شده</TH><TH type="options">وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
        <tbody>{!history.loading&&!history.error&&history.data?.map(row=><TR key={row.id} detail={`/companies/${id}/payroll/deductions/${row.id}`} statistics={{ groups: [row.approved_at ? 'approved' : 'pending'], ids: { month: String(row.fiscal_month) } }}>
          <TD>{toPersianDigits(String(row.fiscal_month))}</TD><TD>{row.branch_name??(row.branch_id?'شعبه نامشخص':'بدون شعبه')}</TD>
          <TD>{formatDateTime(row.created_at)}</TD><TD>{formatOrderAmount(row.liability_irr)}</TD>
          <TD value={row.approved_at ? 'تأیید‌شده' : 'در انتظار تأیید'}><Badge tone={row.approved_at?'success':'neutral'}>{row.approved_at?'تأیید‌شده':'در انتظار تأیید'}</Badge></TD>
          <TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات فهرست ماه ${toPersianDigits(String(row.fiscal_month))}، ${row.branch_name??'همه'}`} actions={[{ id: 'view', label: "مشاهده نسخه", href: `/companies/${id}/payroll/deductions/${row.id}` }]}/></TD>
        </TR>)}</tbody>
      </Table>
    </Panel>
    <DialogPresence>{previewing&&<DeductionPreviewDialog kind={kind} onClose={()=>setPreviewing(false)}/>}</DialogPresence>
  </>;
}

function DeductionPreviewDialog({kind,onClose}:{kind:DeductionKind;onClose:()=>void}){
  const {company:{company_id:id},can,access}=useCompany(),router=useRouter();
  const period=usePayrollPeriod();
  const [branch,setBranch]=useState(access?.branch_scope==='selected'?access.branch_ids[0]??'':'');
  const branches=useResource(can('branches','view')?`payroll-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  const branchOptions=[...(access?.branch_scope==='all'?[{value:'',label:'بدون شعبه'}]:[]),...(branches.data??[]).filter(row=>access?.branch_scope==='all'||access?.branch_ids.includes(row.id)).map(row=>({value:row.id,label:row.name}))];
  const valid=period.valid&&(access?.branch_scope==='all'||Boolean(branch&&access?.branch_ids.includes(branch)));
  const preview=useResource(valid?`payroll-deductions:${id}:${period.numericYear}:${period.month}:${kind}:${branch}`:null,signal=>payrollApi.deductionPreview(id,period.numericYear,period.month,kind,branch,signal));
  const form=useFormSubmit('deduction-save');
  async function save(){
    if(!preview.data||preview.loading||preview.error)return;
    const result=await form.submit(()=>payrollApi.saveDeduction(id,period.numericYear,period.month,kind,branch,preview.data!.digest));
    if(result)router.push(`/companies/${id}/payroll/deductions/${result.id}`);
  }
  return <Dialog open size="lg" title="تهیه و پیش‌نمایش فهرست" onClose={()=>{if(!form.busy)onClose();}}
    footer={<><Button variant="secondary" onClick={onClose} disabled={form.busy}>بستن</Button>{can('payroll','create')&&<Button busy={form.busy} disabled={!preview.data?.snapshot.rows.length||preview.loading||Boolean(preview.error)} onClick={save}>ذخیره نسخه فهرست</Button>}</>}>
    <div className="grid gap-3">
      <PayrollPeriodFields {...period} setMonth={value=>{period.setMonth(value);form.clearErrors();}}/>
      {branchOptions.length>0&&<SelectField id="deduction-branch" label="شعبه" value={branch} options={branchOptions} disabled={form.busy} onChange={event=>{setBranch(event.target.value);form.clearErrors();}}/>}
      {preview.loading?<SkeletonRows/>:preview.error?<ErrorState message={errorMessage(preview.error)} action={<Button onClick={preview.reload}>تلاش مجدد</Button>}/>:preview.data&&<DeductionTable snapshot={preview.data.snapshot}/>}
      <FormMessage>{form.formError}</FormMessage>
    </div>
  </Dialog>;
}

export function DeductionRecordView({listId}:{listId:string}){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const [remitting,setRemitting]=useState(false);
  const resource=useResource(`payroll-deduction:${id}:${listId}`,signal=>payrollApi.deduction(id,listId,signal));
  const [approving,setApproving]=useState(false),form=useFormSubmit('deduction-approve'),toast=useToast();
  const row=resource.data;
  async function approve(){if(!row)return;const result=await form.submit(()=>payrollApi.approveDeduction(id,listId,row.digest));if(result){resource.setData(result);setApproving(false);toast.success('نسخه فهرست تأیید شد.');}}
  return <><PageHeader icon={<FileTextIcon size={24}/>} title={row?.snapshot.kind==='tax'?'فهرست مالیات حقوق':'فهرست بیمه حقوق'}/>
    <Panel className="grid gap-3">{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row&&<><div className="flex flex-wrap justify-between gap-2"><Badge tone={row.approved_at?'success':'warning'}>{row.approved_at?'تأیید‌شده':'در انتظار تأیید'}</Badge></div><dl className="grid gap-2 text-sm sm:grid-cols-2"><DetailField label="زمان ایجاد نسخه" icon={detailIcon('time')}>{formatDateTime(row.created_at)}</DetailField>{row.approved_at&&<DetailField label="زمان تأیید" icon={detailIcon('status')}>{formatDateTime(row.approved_at)}</DetailField>}<DetailField className="sm:col-span-2" label="اثر انگشت نسخه" icon={detailIcon('fingerprint')}><span className="break-all font-mono text-xs" dir="ltr">{row.digest}</span></DetailField></dl><DeductionTable snapshot={row.snapshot} actions={row.approved_at&&can('payroll','export')&&<TableDownloadMenu label="اکسل حسابداری" options={[{format:'xlsx',href:payrollApi.deductionExport(id,listId)}]}/>}/><p className="text-sm text-warning">خروجی حسابداری فهرست است. قالب ارسال قانونی و رسید پذیرش در این گردش موجود نیست.</p><DetailActions>{row.approved_at&&can('payroll','create')&&can('treasury','create')&&<Button icon={detailIcon('receipt')} onClick={()=>setRemitting(true)}>ثبت پرداخت بدهی</Button>}{!row.approved_at&&can('payroll','approve')&&<Button icon={detailIcon('status')} onClick={()=>setApproving(true)}>تأیید نسخه فهرست</Button>}</DetailActions></>}</Panel>
    <DialogPresence>{remitting&&row&&<RemittanceDialog snapshot={row.snapshot} onClose={()=>setRemitting(false)} onSaved={result=>router.push(`/companies/${id}/payroll/deductions/${listId}/remittances/${result.journal.id}`)}/>}</DialogPresence>
    <DialogPresence>{approving&&<ConfirmDialog open title="تأیید نسخه فهرست کسورات" description="مبنای فهرست با اسناد ثبت قطعی حقوق تطبیق داده می‌شود." confirmLabel="تأیید فهرست" busy={form.busy} onCancel={()=>setApproving(false)} onConfirm={approve} error={form.formError}/>}</DialogPresence>
  </>;
}
