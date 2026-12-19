'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { FileTextIcon } from '@phosphor-icons/react';
import { Button,ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ConfirmDialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { FormMessage } from '@/components/ui/field';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { accessApi } from '@/lib/api/access';
import { payrollApi,type DeductionKind,type DeductionSnapshot } from '@/lib/api/payroll';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { RemittanceDialog } from './remittance-dialog';
import { PayrollPeriodFields,usePayrollPeriod } from './payroll-shared';

const labels:Record<string,string>={gross_irr:'ناخالص حقوق',employee_insurance_irr:'بیمه سهم کارکنان',employer_insurance_irr:'بیمه سهم کارفرما',payroll_tax_irr:'مالیات حقوق',liability_irr:'بدهی ثبت‌شده'};
function DeductionTable({snapshot}:{snapshot:DeductionSnapshot}){
  const {company:{company_id:id}}=useCompany();
  const columns=Object.keys(snapshot.totals);
  return <div className="grid gap-3"><p className="text-sm text-muted">{formatDate(snapshot.start_date)} تا {formatDate(snapshot.end_date)}</p>
    {snapshot.pending_slip_ids.length>0&&<p className="rounded-control bg-warning-soft p-3 text-warning text-sm">{toPersianDigits(String(snapshot.pending_slip_ids.length))} فیش در انتظار ثبت قطعی است.</p>}
    {!snapshot.rows.length?<EmptyState icon={<FileTextIcon size={30}/>} title="فیش ثبت قطعی برای این محدوده یافت نشد"/>:<><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{columns.map(key=><div key={key} className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">{labels[key]??key}</p><p className="font-medium">{formatOrderAmount(snapshot.totals[key])}</p></div>)}</div>
    <Table caption="اقلام فهرست کسورات" className="[&_table]:min-w-[700px]"><THead><tr><TH>کارمند و کد</TH>{columns.map(key=><TH key={key}>{labels[key]??key}</TH>)}<TH>سند و نسخه</TH></tr></THead><tbody>{snapshot.rows.map(row=><TR key={row.journal_id}><TD>{row.employee_name}<p className="text-xs text-muted"><bdi>{row.employee_code}</bdi></p></TD>{columns.map(key=><TD key={key}>{formatOrderAmount(String(row[key]??'0'))}</TD>)}<TD><ButtonLink variant="ghost" href={`/companies/${id}/journals/${row.journal_id}`}>مشاهده نسخه {toPersianDigits(String(row.journal_version))}</ButtonLink></TD></TR>)}</tbody></Table></>}
  </div>;
}

export function DeductionView(){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const period=usePayrollPeriod(),[kind,setKind]=useState<DeductionKind>('insurance'),[branch,setBranch]=useState('');
  const branches=useResource(can('branches','view')?`payroll-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  const preview=useResource(period.valid?`payroll-deductions:${id}:${period.numericYear}:${period.month}:${kind}:${branch}`:null,signal=>payrollApi.deductionPreview(id,period.numericYear,period.month,kind,branch,signal));
  const form=useFormSubmit('deduction-save');
  async function save(){
    if(!preview.data)return;
    const result=await form.submit(()=>payrollApi.saveDeduction(id,period.numericYear,period.month,kind,branch,preview.data!.digest));
    if(result)router.push(`/companies/${id}/payroll/deductions/${result.id}`);
  }
  return <><PageHeader icon={<FileTextIcon size={24}/>} title="فهرست بیمه و مالیات حقوق" actions={<ButtonLink href={`/companies/${id}/payroll`}>پرسنل و حقوق</ButtonLink>}/>
    <Panel className="grid gap-3"><PayrollPeriodFields {...period}/><div className="grid gap-3 sm:grid-cols-2"><SelectField id="deduction-kind" label="نوع فهرست" value={kind} options={[{value:'insurance',label:'بیمه'},{value:'tax',label:'مالیات حقوق'}]} onChange={event=>setKind(event.target.value as DeductionKind)}/><SelectField id="deduction-branch" label="شعبه" value={branch} options={[{value:'',label:'بدون شعبه'},...(branches.data??[]).map(row=>({value:row.id,label:row.name}))]} onChange={event=>setBranch(event.target.value)}/></div></Panel>
    <Panel className="grid gap-3"><PanelTitle>پیش‌نمایش مبنای حسابداری فهرست</PanelTitle>{preview.loading?<SkeletonRows/>:preview.error?<ErrorState message={errorMessage(preview.error)} action={<Button onClick={preview.reload}>تلاش مجدد</Button>}/>:preview.data&&<><DeductionTable snapshot={preview.data.snapshot}/>{preview.data.snapshot.rows.length>0&&can('payroll','create')&&<Button className="justify-self-start" busy={form.busy} onClick={save}>ذخیره نسخه فهرست</Button>}</>}<FormMessage>{form.formError}</FormMessage></Panel>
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
    <Panel className="grid gap-3">{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row&&<><div className="flex flex-wrap justify-between gap-2"><Badge tone={row.approved_at?'success':'warning'}>{row.approved_at?'تأییدشده':'در انتظار تأیید'}</Badge>{row.approved_at&&can('payroll','create')&&can('treasury','create')&&<Button onClick={()=>setRemitting(true)}>ثبت پرداخت بدهی</Button>}{row.approved_at&&can('payroll','export')&&<ButtonLink href={payrollApi.deductionExport(id,listId)} download prefetch={false}>دریافت اکسل حسابداری</ButtonLink>}{!row.approved_at&&can('payroll','approve')&&<Button onClick={()=>setApproving(true)}>تأیید نسخه فهرست</Button>}</div><DeductionTable snapshot={row.snapshot}/><p className="text-sm text-warning">خروجی حسابداری فهرست است. قالب ارسال قانونی و رسید پذیرش در این گردش موجود نیست.</p></>}</Panel>
    {remitting&&row&&<RemittanceDialog snapshot={row.snapshot} onClose={()=>setRemitting(false)} onSaved={result=>router.push(`/companies/${id}/payroll/deductions/${listId}/remittances/${result.journal.id}`)}/>}
    {approving&&<ConfirmDialog open title="تأیید نسخه فهرست کسورات" description="مبنای فهرست با اسناد ثبت قطعی حقوق تطبیق داده می‌شود." confirmLabel="تأیید فهرست" busy={form.busy} onCancel={()=>setApproving(false)} onConfirm={approve} error={form.formError}/>}
  </>;
}
