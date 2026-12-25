'use client';
import { DetailField } from '@/components/ui/field';
import { DetailFields, detailIcon } from '@/components/ui/detail';

import { SectionTabs } from '@/components/ui/section-tabs';
import { useState } from 'react';
import { UserIcon } from '@phosphor-icons/react/dist/csr/User';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { RowActions } from '@/components/ui/row-actions';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportRange } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { useToast } from '@/components/ui/toast';
import { masterApi } from '@/lib/api/master-data';
import { payrollApi,type Agreement,type Attendance } from '@/lib/api/payroll';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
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
  const { range } = useReportRange();
  const from = range?.start_date, through = range?.end_date;
  const attendance=useResource(person&&from&&through&&from<=through?`payroll-attendance:${id}:${employeeId}:${from}:${through}`:null,signal=>payrollApi.attendance(id,employeeId,from!,through!,signal));
  const toast=useToast();
  const latest=agreements.data?.[0];
  return <><PageHeader icon={<UserIcon size={24}/>} title={person?.name??'پرونده پرسنلی'}/>
    {people.loading?<SkeletonRows/>:people.error?<ErrorState message={errorMessage(people.error)} action={<Button onClick={people.reload}>تلاش مجدد</Button>}/>:!person?<ErrorState message="پرونده پرسنلی در دسترس نیست."/>:<>
    <Panel className="flex items-center gap-3"><dl><DetailField label="کد پرسنلی" icon={detailIcon('reference')}><bdi>{person.code}</bdi></DetailField></dl><Badge tone={person.is_active?'success':'neutral'}>{person.is_active?'فعال':'بایگانی'}</Badge></Panel>
    <SectionTabs label="پرونده پرسنلی" sections={[
      { value: "agreements", label: "قرارداد", content: <>
        <TableToolbarScope><Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>قرارداد‌های استخدام و اصلاحیه‌ها</PanelTitle>{person.is_active&&!agreements.loading&&!agreements.error&&can('payroll',latest?'edit':'create')&&<Button icon={detailIcon('contract')} onClick={()=>setAgreementEditor(true)}>{latest?'ثبت اصلاحیه':'ثبت قرارداد'}</Button>}</div>
        {can('payroll','export') && !agreements.loading && !agreements.error && <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/payroll/employees/${employeeId}/agreements`}/></TableExchange>}
        {agreements.loading?<SkeletonRows/>:agreements.error?<ErrorState message={errorMessage(agreements.error)} action={<Button onClick={agreements.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption="نسخه‌های قرارداد" className="[&_table]:min-w-[580px]" emptyContent={<EmptyState icon={<UserIcon size={40}/>} title="قراردادی ثبت نشده است"/>}><THead><tr><TH>مرجع و نسخه</TH><TH>عنوان شغل</TH><TH>اعتبار</TH><TH>مزد پایه</TH></tr></THead><tbody>{agreements.data?.length ? agreements.data.map(row=><TR key={row.version} detail={() => setSelected(row)}><TD><TableDataButton onClick={()=>setSelected(row)}>{row.reference} · {toPersianDigits(String(row.version))}</TableDataButton></TD><TD>{row.job_title}</TD><TD>{formatDate(row.effective_from)} – {row.effective_through?formatDate(row.effective_through):'باز'}</TD><TD>{formatOrderAmount(row.base_wage_irr)} · {wageLabels[row.wage_basis]}</TD></TR>) : null}</tbody></Table>}
        </Panel></TableToolbarScope>
      </> },
      { value: "attendance", label: "کارکرد", content: <>
        <TableToolbarScope><Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>کارکرد روزانه</PanelTitle>{person.is_active&&can('payroll','create')&&<Button onClick={()=>setAttendanceEditor({})}>ثبت کارکرد</Button>}</div>
        {from && through && <p className="text-sm text-muted">{formatDate(from)} تا {formatDate(through)}</p>}
        {can('payroll','export') && from && through && from<=through && !attendance.loading && !attendance.error && <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/payroll/employees/${employeeId}/attendance`} query={new URLSearchParams({start_date:from,end_date:through})}/></TableExchange>}
        {attendance.loading?<SkeletonRows/>:attendance.error?<ErrorState message={errorMessage(attendance.error)} action={<Button onClick={attendance.reload}>تلاش مجدد</Button>}/>:<Table caption="کارکرد روزانه" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState title="کارکردی در بازه انتخابی یافت نشد." />}><THead><tr><TH>تاریخ</TH>{Object.values(attendanceLabels).map(label=><TH key={label}>{label}</TH>)}<TH>مدرک</TH><TH>نسخه</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{attendance.data?.length ? attendance.data.map(row=><TR key={row.work_date}><TD>{formatDate(row.work_date)}</TD>{Object.keys(attendanceLabels).map(key=><TD key={key}>{toPersianDigits(String(row[key as keyof typeof attendanceLabels]))}</TD>)}<TD>{row.evidence}</TD><TD>{toPersianDigits(String(row.version))}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${formatDate(row.work_date)}`} actions={[...(person.is_active&&can('payroll','edit') ? [{ id: 'edit', label: "اصلاح", onSelect: ()=>setAttendanceEditor({row}) }] : [])]}/></TD></TR>) : null}</tbody></Table>}
        </Panel></TableToolbarScope>
      </> },
      { value: "payslip", label: "حقوق", content: <>
        <PayslipPanel person={person} agreements={agreements.data??[]}/>
      </> },
      { value: "loans", label: "وام و مساعده", content: <>
        <StaffLoansPanel person={person.id} active={person.is_active}/>
      </> }
    ]}/>
    <DialogPresence>{agreementEditor&&<AgreementDialog person={employeeId} previous={latest} onClose={()=>setAgreementEditor(false)} onSaved={()=>{setAgreementEditor(false);agreements.reload();toast.success('نسخه قرارداد ثبت شد.');}}/>}</DialogPresence>
    <DialogPresence>{attendanceEditor&&<AttendanceDialog person={employeeId} previous={attendanceEditor.row} onClose={()=>setAttendanceEditor(null)} onSaved={()=>{setAttendanceEditor(null);attendance.reload();toast.success('کارکرد ثبت شد.');}}/>}</DialogPresence>
    <DialogPresence>{selected&&<Dialog open placement="end" title={`قرارداد ${selected.reference}`} onClose={()=>setSelected(null)}><DetailFields className="sm:grid-cols-2" fields={[['نسخه', selected.version, 'version'],['تاریخ امضا', formatDate(selected.signed_on), 'date'],['عنوان شغل', selected.job_title, 'work'],['محل کار', selected.workplace, 'location'],['شرایط کار', selected.working_terms, 'contract'],['سایر شرایط', selected.additional_terms??'—', 'note'],['مدرک', selected.evidence, 'evidence']]} /></Dialog>}</DialogPresence>
    </>}
  </>;
}
