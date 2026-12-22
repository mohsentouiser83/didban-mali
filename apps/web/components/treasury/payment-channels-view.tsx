'use client';

import { CreditCardIcon } from '@phosphor-icons/react/dist/csr/CreditCard';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { TreasuryRegisterNavigation } from '@/components/treasury/treasury-register-navigation';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { chartApi } from '@/lib/api/chart';
import { paymentChannelsApi, type ChannelKind } from '@/lib/api/payment-channels';
import { errorMessage } from '@/lib/api/messages';
import { PaymentChannelCreateDialog } from './payment-channel-forms';
import { useCreditReferences } from './credit-controls';
import { DialogPresence } from '@/components/ui/dialog';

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
      {can('treasury','create')&&can('chart_of_accounts','view')&&<Button icon={<PlusIcon size={18}/>} onClick={()=>setCreating(true)}>ثبت کانال</Button>}
    </>}/>
    <TreasuryRegisterNavigation current={'channels'} />
    <Panel>
      {channels.loading?<SkeletonRows/>:channels.error?<ErrorState message={errorMessage(channels.error)} action={<Button onClick={channels.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption="کانال‌های پرداخت" className="[&_table]:min-w-[590px]" emptyContent={<EmptyState icon={<CreditCardIcon size={40} weight="duotone"/>} title="کانال پرداختی ثبت نشده است"/>}><THead><tr><TH>نام و کد</TH><TH>نوع</TH><TH>شعبه</TH><TH>حساب واسط</TH></tr></THead><tbody>{channels.data?.length ? channels.data.map(row=><TR key={row.id}><TD><TableDataLink href={`${base}/channels/${row.id}`}>{row.name}</TableDataLink><p className="text-xs text-muted" dir="ltr">{row.code}</p></TD><TD>{channelLabels[row.kind]}</TD><TD>{row.branch_id?refs.branches.data?.find(b=>b.id===row.branch_id)?.name??'—':'سطح شرکت'}</TD><TD>{chart.data?.find(a=>a.id===row.clearing_account_id)?.title??'—'}</TD></TR>) : null}</tbody></Table>}
    </Panel>
    <DialogPresence>{creating&&<PaymentChannelCreateDialog channels={channels.data??[]} onClose={()=>setCreating(false)} onCreated={row=>router.push(`${base}/channels/${row.id}`)}/>}</DialogPresence>
  </>;
}
