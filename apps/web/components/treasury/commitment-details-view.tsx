'use client';
import { DetailField } from '@/components/ui/field';
import { DetailActions, detailIcon } from '@/components/ui/detail';


import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { creditInstrumentsApi, type InstallmentAmounts, type InstallmentRecord } from '@/lib/api/credit-instruments';
import type { CommitmentEventKind } from '@/lib/api/treasury-documents';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { TreasuryRecord } from './treasury-summary';
import { CommitmentBadge } from './commitments-view';
import { commitmentLabels } from './commitment-entry';
import { CreditEventHistory, useCreditEvents } from './credit-event-panel';
import { CreditEventEntry } from './credit-event-entry';
import { useCreditReferences } from './credit-controls';
import { Dialog } from '@/components/ui/dialog';

const columns: [keyof InstallmentAmounts,string][]=[['principal_irr','اصل'],['interest_irr','سود'],['penalty_irr','جریمه']];

function installmentTotal(parts: InstallmentAmounts) {
  return columns.reduce((total, [field]) => total + BigInt(parts[field]), 0n).toString();
}

export function CommitmentDetailsView({commitmentId}:{commitmentId:string}){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const result=useResource(`commitment:${id}:${commitmentId}`,(signal)=>creditInstrumentsApi.commitment(id,commitmentId,signal));
  const row=result.data,refs=useCreditReferences(row?.branch_id??'');
  const [event,setEvent]=useState<{kind:CommitmentEventKind;installment?:InstallmentRecord}|null>(null);
  const base=`/companies/${id}/treasury`,create=can('treasury_documents','create') && can('treasury_documents','view');
  const loan=row?.kind==='loan';
  const events = useCreditEvents(commitmentId);
  const draw = events.data?.find(item => item.kind === 'loan_draw' && item.status === 'posted');
  const guarantee = events.data?.find(item => item.kind === 'guarantee_record' && item.status === 'posted');
  const [selectedPosition, setSelectedPosition] = useState<number>();
  const selected = row?.installments.find(item => item.position === selectedPosition);
  const canPay = (item: InstallmentRecord) => create && Boolean(draw) && row?.status === 'active' && installmentTotal(item.remaining) !== '0';
  function pay(item: InstallmentRecord) {
    setSelectedPosition(undefined);
    setEvent({ kind: 'loan_payment', installment: item });
  }
  if (row && event && create) return <CreditEventEntry kind={event.kind} scope={row.id} branch={row.branch_id}
    earliestDate={event.installment && draw ? draw.document_date : guarantee?.document_date ?? row.document_date}
    principalCode={draw?.entries.find(entry => entry.side === 'credit')?.account_code}
    amount={row.amount_irr} installment={event.installment} onClose={() => setEvent(null)}
    onCreated={doc => { setEvent(null); router.push(`${base}/operations/${doc.id}`); }} />;
  return <>
    <PageHeader title={row?commitmentLabels[row.kind]:'جزئیات تعهد'} icon={<BankIcon size={24}/>}/>
    {result.loading&&!row?<Panel><SkeletonRows/></Panel>:result.error?<Panel><ErrorState message={errorMessage(result.error)} action={<Button onClick={result.reload}>تلاش مجدد</Button>}/></Panel>:row&&<>
      <TreasuryRecord label={loan ? 'اصل تسهیلات' : 'مبلغ ضمانت‌نامه'} amount={row.amount_irr}
        details={loan ? columns.map(([field, label]) => [
          `ماندهٔ ${label}`, formatOrderAmount(row.installments.reduce((sum, item) => sum + BigInt(item.remaining[field]), 0n).toString()),
        ] as const) : []}
        fields={[
          ['مرجع قرارداد', row.reference, 'reference'],
          ['وضعیت', <CommitmentBadge key="status" status={row.status} />, 'status'],
          ['شعبه', row.branch_id ? refs.branches.data?.find(branch => branch.id === row.branch_id)?.name ?? '—' : 'شعبه مرکزی', 'branch'],
          ['طرف حساب', refs.parties.data?.find(p=>p.id===row.counterparty_id)?.name??'—', 'person'],
          ['تاریخ قرارداد', formatDate(row.document_date), 'date'],
          ['سررسید', formatDate(row.maturity_date), 'schedule'],
          ...(loan?[['بانک', refs.banks.data?.find(b=>b.id===row.bank_account_id)?.name??'—', 'account'],
          ['نوع تسهیلات', row.loan_class==='short_term'?'کوتاه‌مدت':'بلند‌مدت', 'type']] as const : [])
         ]}><dl><DetailField label="مدرک" icon={detailIcon('evidence')}>{row.evidence}</DetailField></dl>
        <DetailActions>
          {create&&row.status==='registered'&&<Button icon={detailIcon('receipt')} onClick={()=>setEvent({kind:loan?'loan_draw':'guarantee_record'})}>{loan?'ثبت دریافت تسهیلات':'ثبت انتظامی ضمانت‌نامه'}</Button>}
          {create&&!loan&&guarantee&&row.status==='active'&&<Button icon={detailIcon('receipt')} onClick={()=>setEvent({kind:'guarantee_release'})}>آزادسازی ضمانت‌نامه</Button>}
        </DetailActions>
      </TreasuryRecord>
      {loan && <Panel className="grid gap-3"><PanelTitle>برنامه اقساط</PanelTitle>
        <Table stickyFirstColumn caption="برنامه و ماندهٔ اقساط">
          <THead><tr><TH>قسط</TH><TH>سررسید</TH><TH>مبلغ کل</TH><TH>پرداخت‌شده</TH><TH>مانده</TH>
            <TH className="w-px"><span className="sr-only">عملیات</span></TH>
          </tr></THead>
          <tbody>{row.installments.map(item => {
            const label = `قسط ${toPersianDigits(String(item.position))}`;
            const open = () => setSelectedPosition(item.position);
            return <TR key={item.position} detail={open}>
              <TD><TableDataButton onClick={open}>{label}</TableDataButton></TD>
              <TD>{formatDate(item.due_date)}</TD>
              <TD>{formatOrderAmount(installmentTotal(item.scheduled))}</TD>
              <TD>{formatOrderAmount(installmentTotal(item.paid))}</TD>
              <TD>{formatOrderAmount(installmentTotal(item.remaining))}</TD>
              <TD className="text-end w-px whitespace-nowrap">
                <RowActions label={`عملیات ${label}`} actions={canPay(item)
                  ? [{ id: 'payment', label: 'ثبت پرداخت', onSelect: () => pay(item) }] : []}/>
              </TD>
            </TR>;
          })}</tbody>
        </Table>
      </Panel>}
      {can('treasury_documents', 'view') && <CreditEventHistory result={events} />}
      {selected && <Dialog open placement="end" title={`قسط ${toPersianDigits(String(selected.position))}`}
        onClose={() => setSelectedPosition(undefined)}
        footer={canPay(selected) && <Button onClick={() => pay(selected)}>ثبت پرداخت</Button>}>
        <TreasuryRecord embedded label="ماندهٔ قسط" amount={installmentTotal(selected.remaining)}
          fields={[[ 'مرجع قرارداد', row.reference, 'reference' ], [ 'سررسید', formatDate(selected.due_date), 'schedule' ]]}>
          <Table caption="ریز قسط" stickyFirstColumn>
            <THead><tr><TH>جزء قسط</TH><TH>مبلغ کل</TH><TH>پرداخت‌شده</TH><TH>مانده</TH></tr></THead>
            <tbody>{columns.map(([field, label]) => <TR key={field}>
              <TD>{label}</TD>
              <TD>{formatOrderAmount(selected.scheduled[field])}</TD>
              <TD>{formatOrderAmount(selected.paid[field])}</TD>
              <TD>{formatOrderAmount(selected.remaining[field])}</TD>
            </TR>)}</tbody>
          </Table>
        </TreasuryRecord>
      </Dialog>}

    </>}
  </>;
}
