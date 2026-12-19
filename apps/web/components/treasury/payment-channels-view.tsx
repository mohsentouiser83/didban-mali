'use client';

import { CreditCardIcon, PlusIcon } from '@phosphor-icons/react';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { chartApi } from '@/lib/api/chart';
import { paymentChannelsApi, type ChannelKind } from '@/lib/api/payment-channels';
import { errorMessage } from '@/lib/api/messages';
import { PaymentChannelCreateDialog } from './payment-channel-forms';
import { useCreditReferences } from './credit-controls';

export const channelLabels:Record<ChannelKind,string>={pos:'کارت‌خوان',gateway:'درگاه پرداخت'};
export function PaymentChannelsView(){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const [creating,setCreating]=useState(false);
  const channels=useResource(`payment-channels:${id}`,(signal)=>paymentChannelsApi.list(id,signal));
  const chart=useResource(can('chart_of_accounts','view')?`treasury-chart:${id}`:null,(signal)=>chartApi.accounts(id,{signal}));
  const refs=useCreditReferences('');
  const base=`/companies/${id}/treasury`;
  return <>
    <PageHeader title="کانال‌های پرداخت" icon={<CreditCardIcon size={24}/>} actions={<>
      <ButtonLink href={base}>خزانه‌داری</ButtonLink>{can('treasury','create')&&can('chart_of_accounts','view')&&<Button icon={<PlusIcon size={18}/>} onClick={()=>setCreating(true)}>ثبت کانال</Button>}
    </>}/>
    <Panel>
      {channels.loading?<SkeletonRows/>:channels.error?<ErrorState message={errorMessage(channels.error)} action={<Button onClick={channels.reload}>تلاش مجدد</Button>}/>:!channels.data?.length?<EmptyState icon={<CreditCardIcon size={32}/>} title="کانال پرداختی ثبت نشده است"/>:
        <Table stickyFirstColumn caption="کانال‌های پرداخت" className="[&_table]:min-w-[590px]"><THead><tr><TH>نام و کد</TH><TH>نوع</TH><TH>شعبه</TH><TH>حساب واسط</TH></tr></THead><tbody>{channels.data.map(row=><TR key={row.id}><TD><ButtonLink variant="ghost" href={`${base}/channels/${row.id}`}>{row.name}</ButtonLink><p className="text-xs text-muted" dir="ltr">{row.code}</p></TD><TD>{channelLabels[row.kind]}</TD><TD>{row.branch_id?refs.branches.data?.find(b=>b.id===row.branch_id)?.name??'—':'سطح شرکت'}</TD><TD>{chart.data?.find(a=>a.id===row.clearing_account_id)?.title??'—'}</TD></TR>)}</tbody></Table>}
    </Panel>
    {creating&&<PaymentChannelCreateDialog channels={channels.data??[]} onClose={()=>setCreating(false)} onCreated={row=>router.push(`${base}/channels/${row.id}`)}/>}
  </>;
}
