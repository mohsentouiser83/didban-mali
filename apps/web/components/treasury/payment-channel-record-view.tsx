'use client';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { SectionTabs } from '@/components/ui/section-tabs';

import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { CardIcon as CreditCardIcon } from '@solar-icons/react/line-duotone/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { chartApi } from '@/lib/api/chart';
import { paymentChannelsApi, type PaymentChannel, type ChannelReceipt, type PayoutReconciliation } from '@/lib/api/payment-channels';
import type { ChannelEventKind } from '@/lib/api/treasury-documents';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { ChannelOperationEntry, ChannelReceiptEntry } from './payment-channel-forms';
import { TreasuryRecord } from './treasury-summary';
import { CreditEventPanel } from './credit-event-panel';
import { useCreditReferences } from './credit-controls';

const reconciliationLabels:Record<PayoutReconciliation['status'],string>={unmatched:'تطبیق‌نیافته',partial:'تطبیق جزئی',matched:'تطبیق کامل',allocation_difference:'اختلاف تخصیص'};
const channelLabels = {pos:'کارت‌خوان',gateway:'درگاه پرداخت'};

export function PaymentChannelRecordView({channelId}:{channelId:string}){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const channels=useResource(`payment-channels:${id}`,(signal)=>paymentChannelsApi.list(id,signal));
  const channel=channels.data?.find(row=>row.id===channelId);
  const canViewReceipts=can('treasury','view')&&can('journals','view');
  const receipts=useResource(channel&&canViewReceipts?`channel-receipts:${id}:${channelId}`:null,(signal)=>paymentChannelsApi.receipts(id,channelId,signal));
  const chart=useResource(can('chart_of_accounts','view')?`treasury-chart:${id}`:null,(signal)=>chartApi.accounts(id,{signal}));
  const refs=useCreditReferences(channel?.branch_id??'');
  const [register,setRegister]=useState(false),[event,setEvent]=useState<ChannelEventKind|null>(null),[voiding,setVoiding]=useState<ChannelReceipt|null>(null);
  const base=`/companies/${id}/treasury`;
  const create = can('treasury','create') && canViewReceipts;
  const operate = can('treasury_documents','create') && can('treasury_documents','view');
  const bank = can('bank_accounts','view');
  const adjust = can('chart_of_accounts','view');
  const hasOpen=receipts.data?.some(row=>!row.void_reason&&BigInt(row.unsettled_irr)>0n);
  const validData=receipts.data&&!receipts.loading&&!receipts.error;
  const total=validData?receipts.data!.reduce((sum,row)=>sum+BigInt(row.unsettled_irr),0n).toString():null;

  if (channel && register && create) return <ChannelReceiptEntry channel={channel}
    onClose={() => setRegister(false)} onCreated={() => { setRegister(false); receipts.reload(); }} />;
  if (channel && event && operate) return <ChannelOperationEntry channel={channel} kind={event}
    receipts={receipts.data ?? []} onClose={() => setEvent(null)}
    onCreated={row => { setEvent(null); router.push(`${base}/operations/${row.id}`); }} />;
  return <>
    <PageHeader title={channel?.name??'جزئیات کانال دریافت'} icon={<CreditCardIcon size={24}/>}/>
    {channels.loading&&!channel?<Panel><SkeletonRows/></Panel>:channels.error?<Panel><ErrorState message={errorMessage(channels.error)} action={<Button onClick={channels.reload}>تلاش مجدد</Button>}/></Panel>:!channel?<Panel><ErrorState message="کانال دریافت در دسترس نیست."/></Panel>:<>
      <TreasuryRecord label="ماندهٔ رسیدهای قابل مشاهده" amount={total} fields={[
        ['کد کانال', channel.code, 'reference'],
        ['نوع کانال', channelLabels[channel.kind], 'type'],
        ['حساب واسط', chart.data?.find(row => row.id === channel.clearing_account_id)?.title ?? '—', 'account'],
        ['شعبه', channel.branch_id ? refs.branches.data?.find(row => row.id === channel.branch_id)?.name ?? '—' : 'شعبه مرکزی', 'branch'],
      ]}>
        <DetailActions>
          {create && <Button icon={detailIcon('receipt')} onClick={() => setRegister(true)}>ثبت رسید</Button>}
          {operate && canViewReceipts && bank && <Button icon={detailIcon('destination')} variant="soft"
            disabled={!hasOpen || !validData} onClick={() => setEvent('channel_payout')}>ثبت واریز تسویه</Button>}
          {operate && canViewReceipts && adjust && <Button icon={detailIcon('difference')} variant="soft"
            disabled={!hasOpen || !validData} onClick={() => setEvent('channel_shortage')}>تعدیل کسری</Button>}
          {operate && bank && adjust && <Button icon={detailIcon('source')} variant="soft"
            onClick={() => setEvent('channel_overage')}>ثبت اضافه واریز</Button>}
        </DetailActions>
      </TreasuryRecord>
      <SectionTabs label="عملیات کانال دریافت" sections={[
        { value: "receipts", label: "رسیدها", content: <>
          <Panel className="grid gap-3"><PanelTitle>رسید‌ها و تخصیص تسویه</PanelTitle>
          {!canViewReceipts?<p className="text-sm text-muted">مشاهدهٔ رسید مستلزم دسترسی به عملیات بانکداری و اسناد حسابداری است.</p>:receipts.loading?<SkeletonRows/>:receipts.error?<ErrorState message={errorMessage(receipts.error)} action={<Button onClick={receipts.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption="رسید‌های کانال" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<CreditCardIcon size={40}/>} title="رسیدی ثبت نشده است"/>}><THead><tr><TH>مرجع و سند</TH><TH>تاریخ</TH><TH>مبلغ</TH><TH>تسویه‌شده</TH><TH>کسری تعدیل‌شده</TH><TH>مانده</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>
            {receipts.data?.length ? receipts.data.map(row=><TR key={row.id} detail={`/companies/${id}/journals/${row.journal_id}`}><TD><TableDataLink href={`/companies/${id}/journals/${row.journal_id}`}>{row.reference}</TableDataLink></TD>
              <TD>{formatDate(row.receipt_date)}</TD><TD>{formatOrderAmount(row.amount_irr)}</TD><TD>{formatOrderAmount(row.payout_irr)}</TD><TD>{formatOrderAmount(row.adjusted_shortage_irr)}</TD><TD>{formatOrderAmount(row.unsettled_irr)}</TD><TD>{row.void_reason?<><Badge>ابطال‌شده</Badge><p className="text-xs">{row.void_reason}</p></>:<Badge tone={row.unsettled_irr==='0'?'success':'warning'}>{row.unsettled_irr==='0'?'تسویه‌شده':'باز'}</Badge>}</TD><TD className="text-end w-px whitespace-nowrap"><RowActions label={`عملیات ${row.reference}`} actions={can('channel_receipts','approve')&&!row.void_reason&&row.allocated_irr==='0' ? [{id:'void',label:'ابطال ثبت رسید',destructive:true,onSelect:()=>setVoiding(row)}] : []}/></TD></TR>) : null}
          </tbody></Table>}
          </Panel>
        </> },
        { value: "events", label: "رویدادها", content: <>
          {can('treasury_documents','view')?<CreditEventPanel scope={channelId}/>:<p className="text-sm text-muted">مجوز مشاهدهٔ عملیات بانکداری لازم است.</p>}
        </> },
        { value: "reconciliation", label: "مغایرت‌گیری", content: can('treasury_documents','view')&&can('payout_reconciliation','view')&&can('treasury','view')&&can('bank_accounts','view')&&<PayoutReconciliationPanel channel={channel}/> }
      ]}/>
      <DialogPresence>{voiding&&<VoidReceiptDialog channel={channel} receipt={voiding} onClose={()=>setVoiding(null)} onSaved={()=>{setVoiding(null);receipts.reload();}}/>}</DialogPresence>
    </>}
  </>;
}

function PayoutReconciliationPanel({channel}:{channel:PaymentChannel}){
  const {company:{company_id:id}}=useCompany();
  const iso = useReportDate('through');
  const [page,setPage]=useState(0);
  const [pageDate,setPageDate]=useState(iso);
  if (pageDate !== iso) { setPageDate(iso); setPage(0); }
  const query=new URLSearchParams({through_date:iso??'',offset:String(page*50),limit:'51'});
  const data=useResource(iso?`payout-reconciliation:${id}:${channel.id}:${query}`:null,(signal)=>paymentChannelsApi.reconciliation(id,channel.id,query,signal));
  return <Panel className="grid gap-3">
    <div className="flex flex-wrap items-end justify-between gap-2"><PanelTitle>مغایرت‌گیری واریز‌های کانال</PanelTitle><p className="text-sm text-muted">تا {formatDate(iso)}</p></div>
    {data.loading?<SkeletonRows/>:data.error?<ErrorState message={errorMessage(data.error)} action={<Button onClick={data.reload}>تلاش مجدد</Button>}/>:iso&&!data.data?.payouts.length?<p className="text-sm text-muted">واریز ثبت قطعی در این تاریخ وجود ندارد.</p>:data.data&&<Table stickyFirstColumn caption="مغایرت‌گیری واریز" className="[&_table]:min-w-[720px]"><THead><tr><TH>مرجع</TH><TH>تاریخ</TH><TH>ناخالص</TH><TH>کارمزد</TH><TH>خالص</TH><TH>تطبیق‌شده</TH><TH>مانده</TH><TH>وضعیت</TH></tr></THead><tbody>{data.data.payouts.slice(0,50).map(row=><TR key={row.payout_id} detail={`/companies/${id}/treasury/operations/${row.payout_id}`}>
      <TD><TableDataLink href={`/companies/${id}/treasury/operations/${row.payout_id}`}>{row.reference}</TableDataLink></TD><TD>{formatDate(row.payout_date)}</TD>
      {[row.gross_irr,row.fee_irr,row.net_irr,row.matched_irr,row.unmatched_irr].map((amount,index)=><TD key={index}>{formatOrderAmount(amount)}</TD>)}
      <TD><Badge tone={row.status==='matched'?'success':'warning'}>{reconciliationLabels[row.status]}</Badge></TD>
    </TR>)}</tbody></Table>}
    {(page>0||(data.data?.payouts.length??0)>50)&&<nav className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={()=>setPage(page-1)}>قبلی</Button><Button variant="secondary" disabled={(data.data?.payouts.length??0)<=50} onClick={()=>setPage(page+1)}>بعدی</Button></nav>}
  </Panel>;
}

function VoidReceiptDialog({channel,receipt,onClose,onSaved}:{channel:PaymentChannel;receipt:ChannelReceipt;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [reason,setReason]=useState('');
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('void-receipt'),toast=useToast();
  async function save(){
    if(!reason.trim()){reject({reason:'علت ابطال را وارد کنید.'});return;}
    const row=await submit(()=>paymentChannelsApi.void(id,channel.id,receipt.id,reason.trim()));
    if(row){toast.success('ثبت رسید ابطال شد.');onSaved();}
  }
  return <Dialog open title="ابطال ثبت رسید کانال" onClose={()=>{if(!busy)onClose();}} footer={<Button variant="destructive" busy={busy} onClick={save}>تأیید ابطال</Button>}><div className="grid gap-3">
    <p>{receipt.reference} · {formatOrderAmount(receipt.amount_irr)}</p><TextAreaField id="void-receipt-reason" label="علت ابطال" required maxLength={240} value={reason} onChange={event=>setReason(event.target.value)} error={fieldErrors.reason}/>
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
