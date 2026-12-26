'use client';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { BanknoteIcon as MoneyIcon } from '@solar-icons/react/line-duotone/banknote';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { DetailField, FormMessage, TextAreaField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { creditInstrumentsApi, type TreasuryCheck } from '@/lib/api/credit-instruments';
import { journalsApi } from '@/lib/api/journals';
import { settlementsApi } from '@/lib/api/settlements';
import { treasuryDocumentsApi, type CheckEventKind } from '@/lib/api/treasury-documents';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { TreasuryRecord } from './treasury-summary';
import { CheckStatusBadge } from './checks-view';
import { CheckEntry } from './check-forms';
import { CreditEventPanel } from './credit-event-panel';
import { CreditEventEntry } from './credit-event-entry';
import { useCreditReferences } from './credit-controls';

export function CheckDetailsView({checkId}:{checkId:string}) {
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const result=useResource(`check:${id}:${checkId}`,(signal)=>creditInstrumentsApi.check(id,checkId,signal));
  const row=result.data;
  const refs=useCreditReferences(row?.branch_id??'');
  const books=useResource(row?.checkbook_id && can('checkbooks','view')?`checkbooks:${id}`:null,(signal)=>creditInstrumentsApi.checkbooks(id,signal));
  const presentment=useResource(row?.presentment_id && can('treasury_documents', 'view') ? `check-presentment:${id}:${row.presentment_id}`:null,(signal)=>treasuryDocumentsApi.get(id,row!.presentment_id!,signal));
  const origin = useResource(
    row?.status === 'outstanding' && can('treasury_documents', 'create') && (
      (row.opening_journal_id && can('journals', 'view')) ||
      (row.settlement_id && can('settlements', 'view') && can(row.direction === 'receipt' ? 'sales' : 'purchasing', 'view'))
    ) ? `check-origin:${id}:${row.id}` : null,
    async signal => row!.opening_journal_id
      ? (await journalsApi.get(id, row!.opening_journal_id, signal)).document_date
      : (await settlementsApi.get(id, row!.direction, row!.settlement_id!, signal)).settlement_date,
  );
  const [cancel,setCancel]=useState(false),[replace,setReplace]=useState(false),[event,setEvent]=useState<CheckEventKind|null>(null);
  const base=`/companies/${id}/treasury`;
  const bank=presentment.data?.payload.instrument_id??books.data?.find(book=>book.id===row?.checkbook_id)?.bank_account_id;
  const settlePath=`/companies/${id}/treasury/${row?.direction==='receipt'?'receipts':'payments'}`;
  const create = can('treasury_documents', 'create') && can('treasury_documents', 'view') && can('bank_accounts', 'view');
  const canSettle = can('settlements', 'create') && can('treasury', 'create') && can('treasury', 'view');
  const earliestDate = row?.presentment_id ? presentment.data?.document_date : origin.data;
  const eventReady = Boolean(earliestDate && (!row?.checkbook_id && !row?.presentment_id || bank));
  if (row && replace && can('checks', 'create')) return <CheckEntry original={row}
    onClose={() => setReplace(false)} onCreated={next => { setReplace(false); router.push(`${base}/checks/${next.id}`); }} />;
  if (row && event && create && eventReady && earliestDate) return <CreditEventEntry kind={event}
    earliestDate={earliestDate} scope={row.id} branch={row.branch_id} amount={row.amount_irr} bankId={bank}
    onClose={() => setEvent(null)} onCreated={doc => { setEvent(null); router.push(`${base}/operations/${doc.id}`); }} />;
  return <>
    <PageHeader title="جزئیات چک" icon={<MoneyIcon size={24}/>}/>
    {result.loading&&!row?<Panel><SkeletonRows/></Panel>:result.error?<Panel><ErrorState message={errorMessage(result.error)} action={<Button onClick={result.reload}>تلاش مجدد</Button>}/></Panel>:row&&<>
      <TreasuryRecord label="مبلغ چک" amount={row.amount_irr} fields={[
          ['شناسه چک', row.reference, 'reference'],
          ['وضعیت', <CheckStatusBadge key="status" status={row.status} />, 'status'],
          ...(row.number ? [['شماره سند', row.number, 'reference'] as const] : []),
          ['نوع', row.direction==='receipt'?'دریافتی':'پرداختی', 'type'],
          ['طرف حساب', refs.parties.data?.find(p=>p.id===row.counterparty_id)?.name??'—', 'person'],
          ['تاریخ چک', formatDate(row.instrument_date), 'date'],
          ['سررسید', formatDate(row.due_date), 'schedule'],
          ['شعبه', row.branch_id ? refs.branches.data?.find(b=>b.id===row.branch_id)?.name ?? '—' : 'شعبه مرکزی', 'branch'],
          ...(row.checkbook_id ? [['دسته‌چک', books.data?.find(book => book.id === row.checkbook_id)?.reference ?? '—', 'reference'] as const] : []),
          ...(bank ? [['حساب بانکی', refs.banks.data?.find(account => account.id === bank)?.name ?? '—', 'account'] as const] : []),
          ...(row.leaf_number?[['شماره برگ', String(row.leaf_number), 'reference']] as const : [])
         ]}>
        <dl><DetailField label="مدرک" icon={detailIcon('evidence')}>{row.evidence}</DetailField></dl>
        {row.cancellation_reason&&<p className="text-sm">علت ابطال: {row.cancellation_reason}</p>}
        <DetailActions>
          {row.replaces_check_id&&<ButtonLink variant="ghost" icon={detailIcon('link')} href={`${base}/checks/${row.replaces_check_id}`}>چک اصلی</ButtonLink>}
          {row.opening_journal_id&&can('journals','view')&&<ButtonLink variant="ghost" icon={detailIcon('link')} href={`/companies/${id}/journals/${row.opening_journal_id}`}>سند افتتاحیه</ButtonLink>}
          {can('settlements','view')&&can('counterparties','view')&&can(row.direction==='receipt'?'sales':'purchasing','view')&&((row.status==='registered'&&canSettle)||row.settlement_id)&&<ButtonLink variant={row.settlement_id?"soft":"primary"} icon={detailIcon('receipt')} href={`${settlePath}?${row.settlement_id?`settlement=${row.settlement_id}`:`check=${row.id}`}`}>{row.settlement_id?'مشاهدهٔ تسویه مرتبط':row.direction==='receipt'?'ثبت دریافت چک':'ثبت پرداخت چک'}</ButtonLink>}
          {row.status==='registered'&&can('checks','approve')&&<Button variant="destructive" icon={detailIcon('cancel')} onClick={()=>setCancel(true)}>ابطال چک</Button>}
          {can('checks','create')&&can('counterparties','view')&&(row.status==='returned'||row.status==='cancelled')&&<Button icon={detailIcon('add')} onClick={()=>setReplace(true)}>ثبت جایگزین</Button>}
          {create&&eventReady&&row.direction==='receipt'&&row.status==='outstanding'&&<Button variant="soft" icon={detailIcon('account')} onClick={()=>setEvent('check_presentment')}>واگذاری به بانک</Button>}
          {create&&eventReady&&(row.status==='outstanding'||row.status==='presented')&&<Button icon={detailIcon('receipt')} onClick={()=>setEvent('check_clearance')}>{row.direction==='receipt'?'ثبت وصول':'ثبت پرداخت چک'}</Button>}
        </DetailActions>
        {Boolean(books.error||presentment.error||origin.error)&&<FormMessage>{errorMessage(books.error||presentment.error||origin.error)}</FormMessage>}
      </TreasuryRecord>
      {can('treasury_documents', 'view') && <CreditEventPanel scope={row.id}/>}
      <DialogPresence>{cancel&&<CancelCheckDialog record={row} onClose={()=>setCancel(false)} onSaved={(next)=>{setCancel(false);result.setData(next);}}/>}</DialogPresence>

    </>}
  </>;
}

function CancelCheckDialog({record,onClose,onSaved}:{record:TreasuryCheck;onClose:()=>void;onSaved:(record:TreasuryCheck)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [reason,setReason]=useState('');
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('check-cancel'),toast=useToast();
  async function save(){
    if(!reason.trim()){reject({reason:'علت ابطال را وارد کنید.'});return;}
    const row=await submit(()=>creditInstrumentsApi.cancelCheck(id,record.id,reason.trim()));
    if(row){toast.success('چک باطل شد.');onSaved(row);}
  }
  return <Dialog open title="ابطال چک" onClose={()=>{if(!busy)onClose();}} footer={<Button variant="destructive" busy={busy} onClick={save}>تأیید ابطال</Button>}><div className="grid gap-3"><p>{record.reference} · {formatOrderAmount(record.amount_irr)}</p><TextAreaField id="check-cancel-reason" label="علت ابطال" required maxLength={240} value={reason} onChange={(event)=>setReason(event.target.value)} error={fieldErrors.reason}/><FormMessage>{formError}</FormMessage></div></Dialog>;
}
