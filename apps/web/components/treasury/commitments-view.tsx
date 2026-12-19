'use client';

import { BankIcon, PlusIcon } from '@phosphor-icons/react';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { creditInstrumentsApi, type CommitmentStatus } from '@/lib/api/credit-instruments';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { commitmentLabels, CommitmentCreateDialog } from './commitment-create-dialog';
import { useCreditReferences } from './credit-controls';

const statusLabels:Record<CommitmentStatus,string>={registered:'ثبت اولیه',active:'فعال',settled:'تسویه‌شده',released:'آزادشده'};
export function CommitmentBadge({status}:{status:CommitmentStatus}){return <Badge tone={status==='active'?'primary':status==='settled'||status==='released'?'success':'neutral'}>{statusLabels[status]}</Badge>;}
export function CommitmentsView(){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const [kind,setKind]=useState(''),[due,setDue]=useState(''),[page,setPage]=useState(0),[creating,setCreating]=useState(false);
  const date=journalDateToIso(due),query=new URLSearchParams({offset:String(page*50),limit:'51'});
  if(kind)query.set('kind',kind);
  if(date)query.set('due_through',date);
  const result=useResource(!due||date?`commitments:${id}:${query}`:null,(signal)=>creditInstrumentsApi.commitments(id,query,signal));
  const refs=useCreditReferences('');
  const base=`/companies/${id}/treasury`;
  return <>
    <PageHeader title="تسهیلات و ضمانت‌نامه‌ها" icon={<BankIcon size={24}/>} actions={<><ButtonLink href={base}>خزانه‌داری</ButtonLink>{can('treasury','create')&&<Button icon={<PlusIcon size={18}/>} onClick={()=>setCreating(true)}>ثبت تعهد</Button>}</>}/>
    <Panel className="grid gap-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField id="commitments-kind" label="نوع تعهد" value={kind} options={[{value:'',label:'همه'},...Object.entries(commitmentLabels).map(([value,label])=>({value,label}))]} onChange={(event)=>{setKind(event.target.value);setPage(0);}}/>
        <TextField id="commitments-due" label="سررسید تا (شمسی)" ltr value={due} onChange={(event)=>{setDue(event.target.value);setPage(0);}} error={due&&!date?'تاریخ معتبر وارد کنید.':undefined}/>
      </div>
      {result.loading?<SkeletonRows/>:result.error?<ErrorState message={errorMessage(result.error)} action={<Button onClick={result.reload}>تلاش مجدد</Button>}/>:(!due||date)&&!result.data?.length?<EmptyState icon={<BankIcon size={32}/>} title="تعهدی ثبت نشده است"/>:result.data&&<Table stickyFirstColumn caption="تسهیلات و ضمانت‌نامه‌ها" className="[&_table]:min-w-[700px]"><THead><tr><TH>مرجع</TH><TH>نوع</TH><TH>طرف حساب</TH><TH>سررسید</TH><TH>مبلغ</TH><TH>وضعیت</TH></tr></THead><tbody>{result.data.slice(0,50).map(row=><TR key={row.id}><TD><ButtonLink variant="ghost" href={`${base}/commitments/${row.id}`}>{row.reference}</ButtonLink></TD><TD>{commitmentLabels[row.kind]}</TD><TD>{refs.parties.data?.find(p=>p.id===row.counterparty_id)?.name??'—'}</TD><TD>{formatDate(row.maturity_date)}</TD><TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD><TD><CommitmentBadge status={row.status}/></TD></TR>)}</tbody></Table>}
      {(page>0||(result.data?.length??0)>50)&&<nav className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={()=>setPage(page-1)}>قبلی</Button><Button variant="secondary" disabled={(result.data?.length??0)<=50} onClick={()=>setPage(page+1)}>بعدی</Button></nav>}
    </Panel>
    {creating&&<CommitmentCreateDialog onClose={()=>setCreating(false)} onCreated={(row)=>router.push(`${base}/commitments/${row.id}`)}/>}
  </>;
}
