'use client';
import { DetailFields, DetailActions, detailIcon } from '@/components/ui/detail';
import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { Button,ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { ErrorState,SkeletonRows,EmptyState } from '@/components/ui/states';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { staffLoanApi,type StaffLoanEventInput } from '@/lib/api/payroll';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { LoanCreateDialog,LoanEventDialog } from './staff-loan-forms';
import { PayrollPosting } from './payroll-shared';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { DialogPresence } from '@/components/ui/dialog';

export function StaffLoansPanel({person,active}:{person:string;active:boolean}){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const [creating,setCreating]=useState<"loan"|"advance"|null>(null),[page,setPage]=useState(0);
  const loans=useResource(`staff-loans:${id}:${person}:${page}`,signal=>staffLoanApi.list(id,person,signal,page*100));
  const base=`/companies/${id}/payroll/${person}/loans`;
  return <Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>وام و مساعده</PanelTitle>{active&&can('payroll','create')&&<div className="flex flex-wrap gap-2"><Button onClick={()=>setCreating("advance")}>ثبت مساعده</Button><Button onClick={()=>setCreating("loan")}>ثبت وام</Button></div>}</div>
  {loans.loading?<SkeletonRows/>:loans.error?<ErrorState message={errorMessage(loans.error)} action={<Button onClick={loans.reload}>تلاش مجدد</Button>}/>:<Table caption="وام و مساعده کارکنان" emptyContent={<EmptyState icon={<WalletIcon size={40}/>} title="وام یا مساعده‌ای ثبت نشده است"/>}><THead><tr><TH>مرجع و نوع</TH><TH>اصل تعهد</TH><TH>مانده</TH><TH>وضعیت</TH></tr></THead><tbody>{loans.data?.length ? loans.data.map(row=><TR key={row.id} detail={`${base}/${row.id}`}><TD><TableDataLink href={`${base}/${row.id}`}>{row.reference}</TableDataLink><p className="text-xs text-muted">{row.kind==='advance'?'مساعده':'وام'}</p></TD><TD>{formatOrderAmount(row.principal_irr)}</TD><TD>{formatOrderAmount(row.outstanding_irr)}</TD><TD><Badge>{row.disbursed?'پرداخت‌شده':'در انتظار پرداخت'}</Badge></TD></TR>) : null}</tbody></Table>}
  {(page>0||loans.data?.length===100)&&<div className="flex gap-2"><Button variant="secondary" disabled={!page} onClick={()=>setPage(value=>value-1)}>قبلی</Button><Button variant="secondary" disabled={loans.data?.length!==100} onClick={()=>setPage(value=>value+1)}>بعدی</Button></div>}
  <DialogPresence>{creating&&<LoanCreateDialog kind={creating} person={person} onClose={()=>setCreating(null)} onSaved={row=>router.push(`${base}/${row.id}`)}/>}</DialogPresence></Panel>;
}
export function StaffLoanView({person,loanId}:{person:string;loanId:string}){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const resource=useResource(`staff-loan:${id}:${person}:${loanId}`,signal=>staffLoanApi.get(id,person,loanId,signal));
  const [event,setEvent]=useState<StaffLoanEventInput['kind']|null>(null);
  const base=`/companies/${id}/payroll/${person}/loans/${loanId}`,loan=resource.data;
  return <><PageHeader icon={<WalletIcon size={24}/>} title={loan?.reference??'وام کارکنان'}/>
    <Panel className="grid gap-3">{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:loan&&<><div className="flex flex-wrap justify-between gap-2"><Badge>{loan.disbursed?'پرداخت‌شده':'در انتظار پرداخت'}</Badge></div><DetailFields fields={[
          ['اصل وام', formatOrderAmount(loan.principal_irr), 'amount'],
          ['مانده', formatOrderAmount(loan.outstanding_irr), 'balance'],
          ['مدرک', loan.evidence, 'evidence'],
        ]} />
        <DetailActions>{can('payroll','create')&&can('journals','create')&&<>{!loan.disbursed&&can('treasury','create')&&<Button icon={detailIcon('source')} variant="primary" onClick={()=>setEvent('disbursement')}>پرداخت اصل</Button>}{loan.disbursed&&BigInt(loan.outstanding_irr)>0n&&<>{can('treasury','create')&&<Button icon={detailIcon('destination')} variant="primary" onClick={()=>setEvent('cash_repayment')}>بازپرداخت نقدی</Button>}<Button icon={detailIcon('amount')} variant="soft" onClick={()=>setEvent('salary_offset')}>کسر از حقوق</Button></>}</>}<ButtonLink variant="soft" icon={detailIcon('link')} href={`/companies/${id}/payroll/${person}`}>پرونده پرسنلی</ButtonLink></DetailActions><PanelTitle>اقساط</PanelTitle><Table caption="برنامه اقساط"><THead><tr><TH>قسط</TH><TH>سررسید</TH><TH>اصل</TH><TH>بازپرداخت</TH><TH>مانده</TH></tr></THead><tbody>{loan.installments.map(row=><TR key={row.position}><TD>{toPersianDigits(String(row.position))}</TD><TD>{formatDate(row.due_on)}</TD><TD>{formatOrderAmount(row.principal_irr)}</TD><TD>{formatOrderAmount(row.repaid_irr)}</TD><TD>{formatOrderAmount(row.remaining_irr)}</TD></TR>)}</tbody></Table><PanelTitle>اسناد ثبت قطعی</PanelTitle>{loan.posted_journal_ids.length?loan.posted_journal_ids.map(journal=><ButtonLink key={journal} variant="soft" icon={detailIcon('evidence')} href={`${base}/events/${journal}`}>مشاهده سند <bdi className="text-xs">{journal.slice(0,8)}</bdi></ButtonLink>):<p className="text-muted text-sm">سندی ثبت قطعی نشده است.</p>}</>}</Panel>
    <DialogPresence>{event&&loan&&<LoanEventDialog loan={loan} kind={event} onClose={()=>setEvent(null)} onSaved={row=>router.push(`${base}/events/${row.journal.id}`)}/>}</DialogPresence>
  </>;
}
export function StaffLoanEventView({person,loanId,journalId}:{person:string;loanId:string;journalId:string}){
  const {company:{company_id:id},can}=useCompany();
  const resource=useResource(`staff-loan-event:${id}:${person}:${loanId}:${journalId}`,signal=>staffLoanApi.event(id,person,loanId,journalId,signal));
  const row=resource.data;
  return <><PageHeader icon={<WalletIcon size={24}/>} title="عملیات وام کارکنان"/><Panel className="grid gap-3">{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row&&<><Badge tone={row.journal.status==='posted'?'success':'warning'}>{row.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</Badge><DetailFields fields={[
          ['مبلغ', formatOrderAmount(row.amount_irr), 'amount'],
          ['تاریخ', formatDate(row.document_date), 'date'],
          ['مدرک', row.evidence, 'evidence'],
        ]} /><JournalPostingReview journal={row.journal}/><DetailActions><ButtonLink variant="soft" icon={detailIcon('link')} href={`/companies/${id}/payroll/${person}/loans/${loanId}`}>وام مرتبط</ButtonLink>{row.journal.status==='draft'&&can('payroll','approve')&&can('payroll','post')&&can('journals','approve')&&can('journals','post')&&(row.kind==='salary_offset'||can('treasury','approve'))&&<div><PayrollPosting journal={row.journal} onPost={()=>staffLoanApi.post(id,person,loanId,row.journal)} onSaved={resource.reload}/></div>}</DetailActions></>}</Panel></>;
}
