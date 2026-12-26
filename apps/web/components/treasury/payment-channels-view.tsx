'use client';

import { CardIcon as CreditCardIcon } from '@solar-icons/react/line-duotone/card';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { chartApi } from '@/lib/api/chart';
import { paymentChannelsApi, type ChannelKind } from '@/lib/api/payment-channels';
import { findSettingsEntry, paymentChannelHref } from '@/lib/settings-catalog';
import { errorMessage } from '@/lib/api/messages';
import { PaymentChannelEntry } from './payment-channel-forms';
import { useCreditReferences } from './credit-controls';

const channelTitle = findSettingsEntry('payment-channels').label;
export const channelLabels:Record<ChannelKind,string>={pos:'کارت‌خوان',gateway:'درگاه پرداخت'};
export function PaymentChannelsView(){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const [creating,setCreating]=useState(false);
  const channels=useResource(`payment-channels:${id}`,(signal)=>paymentChannelsApi.list(id,signal));
  const chart=useResource(can('chart_of_accounts','view')?`treasury-chart:${id}`:null,(signal)=>chartApi.accounts(id,{signal}));
  const refs=useCreditReferences('');
  if (creating && can('treasury','create') && can('chart_of_accounts','view')) return <PaymentChannelEntry
    channels={channels.data ?? []} onClose={() => setCreating(false)}
    onCreated={row => { setCreating(false); router.push(paymentChannelHref(id,row.id)); }} />;
  return <>
    <PageHeader title={channelTitle} icon={<CreditCardIcon size={24}/>} actions={<>
      {can('treasury','create')&&can('chart_of_accounts','view')&&<Button icon={<PlusIcon size={18}/>} onClick={()=>setCreating(true)}>ثبت کانال</Button>}
    </>}/>
    <Panel>
      {channels.loading?<SkeletonRows/>:channels.error?<ErrorState message={errorMessage(channels.error)} action={<Button onClick={channels.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption={channelTitle} className="[&_table]:min-w-[590px]" emptyContent={<EmptyState icon={<CreditCardIcon size={40}/>} title="کانال دریافتی ثبت نشده است"/>}><THead><tr><TH>نام و کد</TH><TH>نوع</TH><TH>شعبه</TH><TH>حساب واسط</TH></tr></THead><tbody>{channels.data?.length ? channels.data.map(row=><TR key={row.id} detail={paymentChannelHref(id,row.id)}><TD><TableDataLink href={paymentChannelHref(id,row.id)}>{row.name}</TableDataLink><p className="text-xs text-muted" dir="ltr">{row.code}</p></TD><TD>{channelLabels[row.kind]}</TD><TD>{row.branch_id?refs.branches.data?.find(b=>b.id===row.branch_id)?.name??'—':'شعبه مرکزی'}</TD><TD>{chart.data?.find(a=>a.id===row.clearing_account_id)?.title??'—'}</TD></TR>) : null}</tbody></Table>}
    </Panel>
  </>;
}
