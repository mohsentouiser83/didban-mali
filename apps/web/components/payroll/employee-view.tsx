'use client';
import { useState } from 'react';
import { UserIcon } from '@phosphor-icons/react/dist/csr/User';
import { Button,ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { TextField } from '@/components/ui/field';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useToast } from '@/components/ui/toast';
import { masterApi } from '@/lib/api/master-data';
import { payrollApi,type Agreement,type Attendance } from '@/lib/api/payroll';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { journalDateInput,journalDateToIso } from '@/lib/journal-format';
import { AgreementDialog,AttendanceDialog } from './personnel-forms';
import { attendanceLabels,wageLabels } from './payroll-shared';
import { PayslipPanel } from './payslip-panel';
import { StaffLoansPanel } from './staff-loan-view';

export function EmployeeView({employeeId}:{employeeId:string}){
  const {company:{company_id:id},can}=useCompany();
  const people=useResource(`payroll-employees:${id}`,signal=>masterApi.list(id,'employee',signal));
  const person=people.data?.find(row=>row.id===employeeId);
  const agreements=useResource(person?`payroll-agreements:${id}:${employeeId}`:null,signal=>payrollApi.agreements(id,employeeId,signal));
  const [agreementEditor,setAgreementEditor]=useState(false),[selected,setSelected]=useState<Agreement|null>(null);
  const [attendanceEditor,setAttendanceEditor]=useState<{row?:Attendance}|null>(null);
  const [start,setStart]=useState(()=>journalDateInput().replace(/\d{2}$|[۰-۹]{2}$/,'۰۱')),[end,setEnd]=useState(journalDateInput);
  const from=journalDateToIso(start),through=journalDateToIso(end);
  const attendance=useResource(person&&from&&through&&from<=through?`payroll-attendance:${id}:${employeeId}:${from}:${through}`:null,signal=>payrollApi.attendance(id,employeeId,from!,through!,signal));
  const toast=useToast();
  const latest=agreements.data?.[0];
  return <><PageHeader icon={<UserIcon size={24}/>} title={person?.name??'پرونده پرسنلی'} actions={<ButtonLink href={`/companies/${id}/payroll`}>پرسنل و حقوق</ButtonLink>}/>
    {people.loading?<SkeletonRows/>:people.error?<ErrorState message={errorMessage(people.error)} action={<Button onClick={people.reload}>تلاش مجدد</Button>}/>:!person?<ErrorState message="پرونده پرسنلی در دسترس نیست."/>:<>
    <Panel className="flex items-center gap-3"><bdi>{person.code}</bdi><Badge tone={person.is_active?'success':'neutral'}>{person.is_active?'فعال':'بایگانی'}</Badge></Panel>
    <TableToolbarScope><Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>قراردادهای استخدام و اصلاحیه‌ها</PanelTitle>{person.is_active&&!agreements.loading&&!agreements.error&&can('payroll',latest?'edit':'create')&&<Button onClick={()=>setAgreementEditor(true)}>{latest?'ثبت اصلاحیه':'ثبت قرارداد'}</Button>}</div>
    {can('payroll','export') && !agreements.loading && !agreements.error && <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/payroll/employees/${employeeId}/agreements`}/></TableExchange>}
    {agreements.loading?<SkeletonRows/>:agreements.error?<ErrorState message={errorMessage(agreements.error)} action={<Button onClick={agreements.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption="نسخه‌های قرارداد" className="[&_table]:min-w-[580px]" emptyContent={<EmptyState icon={<UserIcon size={40} weight="duotone"/>} title="قراردادی ثبت نشده است"/>}><THead><tr><TH>مرجع و نسخه</TH><TH>عنوان شغل</TH><TH>اعتبار</TH><TH>مزد پایه</TH></tr></THead><tbody>{agreements.data?.length ? agreements.data.map(row=><TR key={row.version}><TD><Button variant="ghost" onClick={()=>setSelected(row)}>{row.reference} · {toPersianDigits(String(row.version))}</Button></TD><TD>{row.job_title}</TD><TD>{formatDate(row.effective_from)} – {row.effective_through?formatDate(row.effective_through):'باز'}</TD><TD>{formatOrderAmount(row.base_wage_irr)} · {wageLabels[row.wage_basis]}</TD></TR>) : null}</tbody></Table>}
    </Panel></TableToolbarScope>
    <TableToolbarScope><Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>کارکرد روزانه</PanelTitle>{person.is_active&&can('payroll','create')&&<Button onClick={()=>setAttendanceEditor({})}>ثبت کارکرد</Button>}</div>
    <div className="grid gap-3 sm:grid-cols-2"><TextField id="attendance-from" label="از تاریخ (شمسی)" calendar value={start} ltr onChange={event=>setStart(event.target.value)} error={!from?'تاریخ معتبر وارد کنید.':undefined}/><TextField id="attendance-through" label="تا تاریخ (شمسی)" calendar value={end} ltr onChange={event=>setEnd(event.target.value)} error={!through||(from&&through<from)?'تاریخ معتبر وارد کنید.':undefined}/></div>
    {can('payroll','export') && from && through && from<=through && !attendance.loading && !attendance.error && <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/payroll/employees/${employeeId}/attendance`} query={new URLSearchParams({start_date:from,end_date:through})}/></TableExchange>}
    {attendance.loading?<SkeletonRows/>:attendance.error?<ErrorState message={errorMessage(attendance.error)} action={<Button onClick={attendance.reload}>تلاش مجدد</Button>}/>:<Table caption="کارکرد روزانه" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState title="کارکردی در بازه انتخابی یافت نشد." />}><THead><tr><TH>تاریخ</TH>{Object.values(attendanceLabels).map(label=><TH key={label}>{label}</TH>)}<TH>مدرک</TH><TH>نسخه</TH><TH>عملیات</TH></tr></THead><tbody>{attendance.data?.length ? attendance.data.map(row=><TR key={row.work_date}><TD>{formatDate(row.work_date)}</TD>{Object.keys(attendanceLabels).map(key=><TD key={key}>{toPersianDigits(String(row[key as keyof typeof attendanceLabels]))}</TD>)}<TD>{row.evidence}</TD><TD>{toPersianDigits(String(row.version))}</TD><TD>{person.is_active&&can('payroll','edit')&&<Button variant="secondary" onClick={()=>setAttendanceEditor({row})}>اصلاح</Button>}</TD></TR>) : null}</tbody></Table>}
    </Panel></TableToolbarScope>
    <PayslipPanel person={person} agreements={agreements.data??[]}/>
    <StaffLoansPanel person={person.id} active={person.is_active}/>
    <DialogPresence>{agreementEditor&&<AgreementDialog person={employeeId} previous={latest} onClose={()=>setAgreementEditor(false)} onSaved={()=>{setAgreementEditor(false);agreements.reload();toast.success('نسخه قرارداد ثبت شد.');}}/>}</DialogPresence>
    <DialogPresence>{attendanceEditor&&<AttendanceDialog person={employeeId} previous={attendanceEditor.row} onClose={()=>setAttendanceEditor(null)} onSaved={()=>{setAttendanceEditor(null);attendance.reload();toast.success('کارکرد ثبت شد.');}}/>}</DialogPresence>
    <DialogPresence>{selected&&<Dialog open title={`قرارداد ${selected.reference}`} onClose={()=>setSelected(null)}><dl className="grid grid-cols-2 gap-3 text-sm">{[['نسخه',selected.version],['تاریخ امضا',formatDate(selected.signed_on)],['عنوان شغل',selected.job_title],['محل کار',selected.workplace],['شرایط کار',selected.working_terms],['سایر شرایط',selected.additional_terms??'—'],['مدرک',selected.evidence]].map(([label,value])=><div key={label} className="grid gap-1"><dt className="text-muted">{label}</dt><dd>{value}</dd></div>)}</dl></Dialog>}</DialogPresence>
    </>}
  </>;
}
