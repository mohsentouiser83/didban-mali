'use client';
import { TableDownloadMenu } from '@/components/ui/workbook-export-link';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { FileTextIcon } from '@phosphor-icons/react/dist/csr/FileText';
import { Button,ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { DialogPresence, ConfirmDialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { FormMessage } from '@/components/ui/field';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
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
function DeductionTable({snapshot}:{snapshot:DeductionSnapshot}){
  const {company:{company_id:id}}=useCompany();
  const columns=Object.keys(snapshot.totals);
  return <div className="grid gap-3"><p className="text-sm text-muted">{formatDate(snapshot.start_date)} تا {formatDate(snapshot.end_date)}</p>
    {snapshot.pending_slip_ids.length>0&&<p className="rounded-control bg-warning-soft p-3 text-warning text-sm">{toPersianDigits(String(snapshot.pending_slip_ids.length))} فیش در انتظار ثبت قطعی است.</p>}
    {snapshot.rows.length>0&&<div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{columns.map(key=><div key={key} className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">{labels[key]??key}</p><p className="font-medium">{formatOrderAmount(snapshot.totals[key])}</p></div>)}</div>}
    <Table caption="اقلام فهرست کسورات" emptyContent={<EmptyState icon={<FileTextIcon size={40} weight="duotone"/>} title="فیش ثبت قطعی برای این محدوده یافت نشد"/>} className="[&_table]:min-w-[700px]"><THead><tr><TH>کارمند و کد</TH>{columns.map(key=><TH key={key}>{labels[key]??key}</TH>)}<TH>سند و نسخه</TH></tr></THead><tbody>{snapshot.rows.map(row=><TR key={row.journal_id}><TD>{row.employee_name}<p className="text-xs text-muted"><bdi>{row.employee_code}</bdi></p></TD>{columns.map(key=><TD key={key}>{formatOrderAmount(String(row[key]??'0'))}</TD>)}<TD><ButtonLink variant="ghost" href={`/companies/${id}/journals/${row.journal_id}`}>مشاهده نسخه {toPersianDigits(String(row.journal_version))}</ButtonLink></TD></TR>)}</tbody></Table>
  </div>;
}

export function DeductionView(){
  const {year}=useCompanyPeriod();
  return <DeductionPeriod key={year ?? "unselected"}/>;
}

function DeductionPeriod(){
  const {company:{company_id:id},can,access}=useCompany(),router=useRouter();
  const period=usePayrollPeriod(),[kind,setKind]=useState<DeductionKind>('insurance'),[branch,setBranch]=useState(access?.branch_scope==='selected'?access.branch_ids[0]??'':''),[page,setPage]=useState(0);
  const branches=useResource(can('branches','view')?`payroll-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  const preview=useResource(period.valid?`payroll-deductions:${id}:${period.numericYear}:${period.month}:${kind}:${branch}`:null,signal=>payrollApi.deductionPreview(id,period.numericYear,period.month,kind,branch,signal));
  const history=useResource(period.valid?`payroll-deduction-history:${id}:${period.numericYear}:${period.month}:${kind}:${branch}:${page}`:null,signal=>payrollApi.deductionHistory(id,period.numericYear,period.month,kind,branch,page*50,signal));
  const form=useFormSubmit('deduction-save');
  async function save(){
    if(!preview.data)return;
    const result=await form.submit(()=>payrollApi.saveDeduction(id,period.numericYear,period.month,kind,branch,preview.data!.digest));
    if(result)router.push(`/companies/${id}/payroll/deductions/${result.id}`);
  }
  return <><PageHeader icon={<FileTextIcon size={24}/>} title="فهرست بیمه و مالیات حقوق"/>
    <Panel className="grid gap-3"><PayrollPeriodFields {...period} setMonth={value=>{period.setMonth(value);setPage(0);}}/><div className="grid gap-3 sm:grid-cols-2"><SelectField id="deduction-kind" label="نوع فهرست" value={kind} options={[{value:'insurance',label:'بیمه'},{value:'tax',label:'مالیات حقوق'}]} onChange={event=>{setKind(event.target.value as DeductionKind);setPage(0);}}/><SelectField id="deduction-branch" label="شعبه" value={branch} options={[...(access?.branch_scope==='all'?[{value:'',label:'بدون شعبه'}]:[]),...(branches.data??[]).filter(row=>access?.branch_scope==='all'||access?.branch_ids.includes(row.id)).map(row=>({value:row.id,label:row.name}))]} onChange={event=>{setBranch(event.target.value);setPage(0);}}/></div></Panel>
    <Panel className="grid gap-3"><PanelTitle>پیش‌نمایش مبنای حسابداری فهرست</PanelTitle>{preview.loading?<SkeletonRows/>:preview.error?<ErrorState message={errorMessage(preview.error)} action={<Button onClick={preview.reload}>تلاش مجدد</Button>}/>:preview.data&&<><DeductionTable snapshot={preview.data.snapshot}/>{preview.data.snapshot.rows.length>0&&can('payroll','create')&&<Button className="justify-self-start" busy={form.busy} onClick={save}>ذخیره نسخه فهرست</Button>}</>}<FormMessage>{form.formError}</FormMessage></Panel>
    <Panel className="grid gap-3"><PanelTitle>نسخه‌های ذخیره‌شده فهرست</PanelTitle>{history.loading?<SkeletonRows/>:history.error?<ErrorState message={errorMessage(history.error)} action={<Button onClick={history.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption="سوابق کسورات حقوق" emptyContent={<EmptyState icon={<FileTextIcon size={40} weight="duotone"/>} title="نسخه‌ای برای این محدوده ذخیره نشده است"/>}><THead><tr><TH>زمان ایجاد</TH><TH>بدهی ثبت‌شده</TH><TH>وضعیت</TH><TH>نسخه</TH></tr></THead><tbody>{history.data?.length ? history.data.map(row=><TR key={row.id}><TD>{formatDateTime(row.created_at)}</TD><TD>{formatOrderAmount(row.snapshot.totals.liability_irr)}</TD><TD><Badge tone={row.approved_at?'success':'neutral'}>{row.approved_at?'تأییدشده':'در انتظار تأیید'}</Badge></TD><TD><ButtonLink variant="ghost" href={`/companies/${id}/payroll/deductions/${row.id}`}>مشاهده نسخه</ButtonLink></TD></TR>) : null}</tbody></Table>}{(page>0||history.data?.length===50)&&<div className="flex gap-2 items-center"><Button variant="secondary" disabled={page===0} onClick={()=>setPage(page-1)}>قبلی</Button><span className="text-sm text-muted">صفحه {toPersianDigits(String(page+1))}</span><Button variant="secondary" disabled={history.data?.length!==50} onClick={()=>setPage(page+1)}>بعدی</Button></div>}</Panel>
  </>;
}

export function DeductionRecordView({listId}:{listId:string}){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const [remitting,setRemitting]=useState(false);
  const resource=useResource(`payroll-deduction:${id}:${listId}`,signal=>payrollApi.deduction(id,listId,signal));
  const [approving,setApproving]=useState(false),form=useFormSubmit('deduction-approve'),toast=useToast();
  const row=resource.data;
  async function approve(){if(!row)return;const result=await form.submit(()=>payrollApi.approveDeduction(id,listId,row.digest));if(result){resource.setData(result);setApproving(false);toast.success('نسخه فهرست تأیید شد.');}}
  return <><PageHeader icon={<FileTextIcon size={24}/>} title={row?.snapshot.kind==='tax'?'فهرست مالیات حقوق':'فهرست بیمه حقوق'} actions={<ButtonLink href={`/companies/${id}/payroll/deductions`}>فهرست‌های حقوق</ButtonLink>}/>
    <Panel className="grid gap-3">{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row&&<><div className="flex flex-wrap justify-between gap-2"><Badge tone={row.approved_at?'success':'warning'}>{row.approved_at?'تأییدشده':'در انتظار تأیید'}</Badge>{row.approved_at&&can('payroll','create')&&can('treasury','create')&&<Button onClick={()=>setRemitting(true)}>ثبت پرداخت بدهی</Button>}{row.approved_at&&can('payroll','export')&&<TableDownloadMenu label="اکسل حسابداری" options={[{format:'xlsx',href:payrollApi.deductionExport(id,listId)}]}/>}{!row.approved_at&&can('payroll','approve')&&<Button onClick={()=>setApproving(true)}>تأیید نسخه فهرست</Button>}</div><dl className="grid gap-2 text-sm sm:grid-cols-2"><div><dt className="text-muted">زمان ایجاد نسخه</dt><dd>{formatDateTime(row.created_at)}</dd></div>{row.approved_at&&<div><dt className="text-muted">زمان تأیید</dt><dd>{formatDateTime(row.approved_at)}</dd></div>}<div className="sm:col-span-2"><dt className="text-muted">اثر انگشت نسخه</dt><dd className="text-xs break-all" dir="ltr">{row.digest}</dd></div></dl><DeductionTable snapshot={row.snapshot}/><p className="text-sm text-warning">خروجی حسابداری فهرست است. قالب ارسال قانونی و رسید پذیرش در این گردش موجود نیست.</p></>}</Panel>
    <DialogPresence>{remitting&&row&&<RemittanceDialog snapshot={row.snapshot} onClose={()=>setRemitting(false)} onSaved={result=>router.push(`/companies/${id}/payroll/deductions/${listId}/remittances/${result.journal.id}`)}/>}</DialogPresence>
    <DialogPresence>{approving&&<ConfirmDialog open title="تأیید نسخه فهرست کسورات" description="مبنای فهرست با اسناد ثبت قطعی حقوق تطبیق داده می‌شود." confirmLabel="تأیید فهرست" busy={form.busy} onCancel={()=>setApproving(false)} onConfirm={approve} error={form.formError}/>}</DialogPresence>
  </>;
}
