'use client';
import { DetailField } from '@/components/ui/field';
import { DetailFields, DetailActions, detailIcon } from '@/components/ui/detail';

import { SectionTabs } from '@/components/ui/section-tabs';

import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { creditInstrumentsApi, type InstallmentAmounts, type InstallmentRecord } from '@/lib/api/credit-instruments';
import type { CommitmentEventKind } from '@/lib/api/treasury-documents';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { CommitmentBadge } from './commitments-view';
import { commitmentLabels } from './commitment-create-dialog';
import { CreditEventPanel } from './credit-event-panel';
import { CreditEventDialog } from './credit-event-dialog';
import { useCreditReferences } from './credit-controls';
import { DialogPresence } from '@/components/ui/dialog';

const columns: [keyof InstallmentAmounts,string][]=[['principal_irr','اصل'],['interest_irr','سود'],['penalty_irr','جریمه']];
export function CommitmentDetailsView({commitmentId}:{commitmentId:string}){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const result=useResource(`commitment:${id}:${commitmentId}`,(signal)=>creditInstrumentsApi.commitment(id,commitmentId,signal));
  const row=result.data,refs=useCreditReferences(row?.branch_id??'');
  const [event,setEvent]=useState<{kind:CommitmentEventKind;installment?:InstallmentRecord}|null>(null);
  const base=`/companies/${id}/treasury`,create=can('treasury','create');
  const loan=row?.kind==='loan';
  return <>
    <PageHeader title={row?commitmentLabels[row.kind]:'جزئیات تعهد'} icon={<BankIcon size={24}/>}/>
    {result.loading&&!row?<Panel><SkeletonRows/></Panel>:result.error?<Panel><ErrorState message={errorMessage(result.error)} action={<Button onClick={result.reload}>تلاش مجدد</Button>}/></Panel>:row&&<>
      <Panel className="grid gap-4">
        <div className="flex flex-wrap justify-between items-center gap-2"><PanelTitle>{row.reference}</PanelTitle><CommitmentBadge status={row.status}/></div>
        <DetailFields fields={[
          ['طرف حساب', refs.parties.data?.find(p=>p.id===row.counterparty_id)?.name??'—', 'person'],
          ['مبلغ', formatOrderAmount(row.amount_irr), 'amount'],
          ['تاریخ قرارداد', formatDate(row.document_date), 'date'],
          ['سررسید', formatDate(row.maturity_date), 'schedule'],
          ...(loan?[['بانک', refs.banks.data?.find(b=>b.id===row.bank_account_id)?.name??'—', 'account'],
          ['نوع تسهیلات', row.loan_class==='short_term'?'کوتاه‌مدت':'بلند‌مدت', 'type']] as const : [])
        ]} /><dl><DetailField label="مدرک" icon={detailIcon('evidence')}>{row.evidence}</DetailField></dl>
        <DetailActions>
          {create&&row.status==='registered'&&<Button icon={detailIcon('receipt')} onClick={()=>setEvent({kind:loan?'loan_draw':'guarantee_record'})}>{loan?'ثبت دریافت تسهیلات':'ثبت انتظامی ضمانت‌نامه'}</Button>}
          {create&&!loan&&row.status==='active'&&<Button icon={detailIcon('receipt')} onClick={()=>setEvent({kind:'guarantee_release'})}>آزادسازی ضمانت‌نامه</Button>}
        </DetailActions>
      </Panel>
      <SectionTabs label="جزئیات تعهد" sections={[
        {value: 'installments', label: 'اقساط', content: loan&&<Panel className="grid gap-3"><PanelTitle>برنامه اقساط</PanelTitle>
        <Table stickyFirstColumn caption="برنامه و ماندهٔ اقساط" className="[&_table]:min-w-[760px]"><THead><tr><TH>قسط و سررسید</TH>{columns.map(([field,label])=><TH key={field}>{label} برنامه‌ریزی‌شده</TH>)}{columns.map(([field,label])=><TH key={field}>{label} پرداخت‌شده</TH>)}{columns.map(([field,label])=><TH key={field}>مانده {label}</TH>)}<TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>
          {row.installments.map(item=><TR key={item.position}><TD><span>قسط {toPersianDigits(String(item.position))}</span><p className="text-xs text-muted whitespace-nowrap">{formatDate(item.due_date)}</p></TD>
            {([item.scheduled,item.paid,item.remaining]).flatMap((values,index)=>columns.map(([field])=><TD key={`${index}:${field}`} className="whitespace-nowrap">{formatOrderAmount(values[field])}</TD>))}
            <TD className="text-end w-px whitespace-nowrap"><RowActions label={`عملیات قسط ${toPersianDigits(String(item.position))}`} actions={create&&row.status==='active'&&Object.values(item.remaining).some(value=>value!=='0') ? [{id:'payment',label:'ثبت پرداخت',onSelect:()=>setEvent({kind:'loan_payment',installment:item})}] : []}/></TD>
          </TR>)}
        </tbody></Table>
      </Panel>},
        {value: 'events', label: 'سوابق عملیات', content: <CreditEventPanel scope={row.id}/>}
      ]}/>
      <DialogPresence>{event&&<CreditEventDialog kind={event.kind} scope={row.id} branch={row.branch_id} amount={row.amount_irr} installment={event.installment} onClose={()=>setEvent(null)} onCreated={(doc)=>router.push(`${base}/operations/${doc.id}`)}/>}</DialogPresence>
    </>}
  </>;
}
