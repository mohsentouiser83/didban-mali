'use client';

import { SectionTabs } from '@/components/ui/section-tabs';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { FormMessage } from '@/components/ui/field';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { useEmployeePayroll } from '@/hooks/use-employee-payroll';
import { CalculationDetails, WorkDetails } from './work-summary';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { payrollApi,componentLabels,salaryOffsets,type Agreement,type Payment,type Payslip } from '@/lib/api/payroll';
import type { MasterRecord } from '@/lib/api/master-data';
import { formatOrderAmount } from '@/lib/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { PayrollPeriodFields, PayrollPosting } from './payroll-shared';
import { PayslipDialog,PaymentDialog } from './payslip-forms';

export function PayslipPanel({person,agreements,period,work,slip,canWork}:{
  person:MasterRecord;agreements:Agreement[];
} & ReturnType<typeof useEmployeePayroll>){
  const {company:{company_id:id},can}=useCompany();
  const {numericYear:year,month}=period;
  const [editor,setEditor]=useState<"regular"|"termination"|null>(null);
  const toast=useToast();
  const record=slip.data;
  const calculation=record?.evidence.calculation;
  const lastSegment=calculation?.work.segments.at(-1);
  const allowTermination=!lastSegment||agreements.some(row=>
    row.version===lastSegment.agreement_version&&row.effective_through===lastSegment.end_date);
  const outdated=record?.journal.status==='draft'&&canWork&&
    (work.data?.version||calculation)&&!work.data?.confirmed;
  const canPost=!outdated&&can('payslips','approve')&&can('payslips','post')&&can('journals','approve')&&can('journals','post');
  return <Panel className="grid gap-4"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>فیش حقوق و سند تعهد ماهانه</PanelTitle>{period.valid&&!slip.loading&&!slip.error&&person.is_active&&can('payslips','create')&&record?.journal.status!=='posted'&&(!work.data?.version||work.data.confirmed)&&<div className="flex flex-wrap gap-2">{record&&!record.evidence.calculation&&<Button onClick={()=>setEditor("regular")}>بازآماده‌سازی فیش دوره</Button>}{allowTermination&&<Button onClick={()=>setEditor("termination")}>{record?"بازآماده‌سازی تسویه پایان خدمت":"تهیه تسویه پایان خدمت"}</Button>}</div>}</div>
    <PayrollPeriodFields {...period}/>
    {outdated&&<FormMessage tone="warning">کارکرد تغییر کرده است. فیش را از بخش کارکرد ماهانه دوباره محاسبه و تأیید کنید.</FormMessage>}
    {slip.loading?<SkeletonRows/>:slip.error?<ErrorState message={errorMessage(slip.error)} action={<Button onClick={slip.reload}>تلاش مجدد</Button>}/>:record?<><div className="flex items-center gap-3"><Badge tone={record.journal.status==='posted'?'success':'warning'}>{record.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</Badge><span className="text-sm text-muted">{record.evidence.payment_due_date?formatDate(record.evidence.payment_due_date):'سررسید نامشخص'}</span></div>
    <div className="grid gap-3 sm:grid-cols-3">{[['حقوق ناخالص',record.evidence.amounts.gross_irr],['خالص پرداختنی',record.evidence.amounts.net_irr],['بیمه سهم کارفرما',record.evidence.amounts.employer_insurance_irr]].map(([label,value])=><div key={label} className="rounded-control border border-border bg-surface p-3"><p className="text-sm text-muted">{label}</p><p className="mt-1 font-medium">{formatOrderAmount(value)}</p></div>)}</div>
    <SectionTabs label="فیش حقوق" sections={[
      {value: 'components', label: 'اجزای فیش', content: <><Table caption="اجزای فیش حقوق"><THead><tr><TH>شرح</TH><TH>مبلغ</TH></tr></THead><tbody>{Object.entries(componentLabels).map(([field,label])=><TR key={field}><TD>{label}</TD><TD>{formatOrderAmount(record.evidence.amounts[field as keyof typeof componentLabels])}</TD></TR>)}</tbody></Table><p className="text-sm">مدرک کارکرد {record.evidence.attendance_evidence}</p><p className="text-sm">مدرک نرخ‌ها {record.evidence.rates_evidence}</p></>},
      {value:'calculation',label:'ریز محاسبات',content:record.evidence.calculation&&<>
        <CalculationDetails review={record.evidence.calculation}/><WorkDetails snapshot={record.evidence.calculation.work}/>
      </>},
      {value: 'journal', label: 'سند حسابداری', content: <><JournalPostingReview journal={record.journal}/>
    {record.journal.status==='draft'&&canPost&&<div><PayrollPosting journal={record.journal} onPost={()=>payrollApi.post(id,person.id,year,month,record.journal)} onSaved={()=>{slip.reload();work.reload();toast.success('سند حقوق ثبت قطعی شد.');}}/></div>}</>},
      {value: 'payments', label: 'پرداخت‌ها', content: record.journal.status==='posted'&&<PaymentsPanel key={record.id} person={person} slip={record}/>}
    ]}/></>:period.valid?<p className="text-sm text-muted">فیش این دوره از بخش کارکرد ماهانه تهیه می‌شود.</p>:<p className="text-danger text-sm">سال مالی معتبر وارد کنید.</p>}
    <DialogPresence>{editor&&<PayslipDialog mode={editor} person={person.id} year={year} month={month} previous={record??undefined} agreements={agreements} onClose={()=>setEditor(null)} onSaved={()=>{setEditor(null);slip.reload();toast.success('پیش‌نویس فیش آماده شد.');}}/>}</DialogPresence>
  </Panel>;
}

function PaymentsPanel({person,slip}:{person:MasterRecord;slip:Payslip}){
  const {company:{company_id:id},can}=useCompany();
  const {fiscal_year:year,fiscal_month:month}=slip;
  const payments=useResource(`payroll-payments:${id}:${slip.id}`,signal=>payrollApi.payments(id,person.id,year,month,signal));
  const offsets=useResource(can('treasury','view')?`payroll-offsets:${id}:${slip.id}`:null,signal=>salaryOffsets(id,person.id,slip.id,signal));
  const [creating,setCreating]=useState(false),[selected,setSelected]=useState<Payment|null>(null);
  const form=useFormSubmit('payment-reprepare'),toast=useToast();
  const net=slip.evidence.amounts.net_irr;
  const paid=payments.data?.filter(p=>p.journal.status==='posted').reduce((total,row)=>total+BigInt(row.amount_irr),0n);
  const balance=paid!==undefined&&offsets.data!==undefined&&!offsets.error?BigInt(net)-paid-offsets.data:undefined;
  const canPost=can('payroll','approve')&&can('payroll','post')&&can('treasury','approve')&&can('journals','approve')&&can('journals','post');
  return <div className="grid gap-3 border-t border-border pt-4"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>پرداخت‌های حقوق</PanelTitle>{paid!==undefined&&(balance===undefined||balance>0n)&&can('payroll','create')&&can('treasury','view')&&<Button onClick={()=>setCreating(true)}>ثبت پرداخت</Button>}</div>
  {paid!==undefined&&<p className="text-sm">پرداخت قطعی {formatOrderAmount(paid.toString())}</p>}{balance!==undefined&&<p className="text-sm">مانده پرداختنی {formatOrderAmount(balance.toString())}</p>}{offsets.data!==undefined&&offsets.data>0n&&<p className="text-sm">کسر از حقوق بابت وام {formatOrderAmount(offsets.data.toString())}</p>}{!!offsets.error&&<ErrorState message="مانده پس از کسر وام قابل محاسبه نیست." action={<Button onClick={offsets.reload}>تلاش مجدد</Button>}/>}
  <TableToolbarScope>  {can('payroll','export') && !payments.loading && !payments.error && <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/payroll/employees/${person.id}/payslips/${year}/${month}/payments`}/></TableExchange>}
  {payments.loading?<SkeletonRows/>:payments.error?<ErrorState message={errorMessage(payments.error)} action={<Button onClick={payments.reload}>تلاش مجدد</Button>}/>:<Table caption="پرداخت‌های حقوق" emptyContent={<EmptyState title="پرداختی ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>تاریخ</TH><TH>مبلغ</TH><TH>وضعیت</TH></tr></THead><tbody>{payments.data?.length ? payments.data.map(row=><TR key={row.id} detail={() => setSelected(row)}><TD><TableDataButton onClick={()=>setSelected(row)}>{row.reference}</TableDataButton></TD><TD>{formatDate(row.payment_date)}</TD><TD>{formatOrderAmount(row.amount_irr)}</TD><TD><Badge tone={row.journal.status==='posted'?'success':'warning'}>{row.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</Badge></TD></TR>) : null}</tbody></Table>}</TableToolbarScope>
  <DialogPresence>{creating&&<PaymentDialog person={person.id} year={year} month={month} onClose={()=>setCreating(false)} onSaved={()=>{setCreating(false);payments.reload();toast.success('پیش‌نویس پرداخت ثبت شد.');}}/>}</DialogPresence>
  <DialogPresence>{selected&&<Dialog open title={selected.reference} size="lg" onClose={()=>{setSelected(null);form.clearErrors();}} footer={selected.journal.status==='draft'&&<>{can('payroll','edit')&&<Button variant="secondary" busy={form.busy} onClick={async()=>{const result=await form.submit(()=>payrollApi.preparePayment(id,person.id,year,month,selected));if(result){setSelected(result);payments.reload();}}}>بازآماده‌سازی</Button>}{canPost&&<PayrollPosting journal={selected.journal} onPost={()=>payrollApi.postPayment(id,person.id,year,month,selected)} onSaved={()=>{setSelected(null);payments.reload();toast.success('پرداخت ثبت قطعی شد.');}}/>}</>}><div className="grid gap-3"><p>{selected.evidence}</p><JournalPostingReview journal={selected.journal}/><FormMessage>{form.formError}</FormMessage></div></Dialog>}</DialogPresence>
  </div>;
}
