'use client';

import { ClockCircleIcon as ClockIcon } from '@solar-icons/react/line-duotone/clock-circle';
import { CoinsIcon } from '@solar-icons/react/line-duotone/coins';
import { HandShakeIcon as HandshakeIcon } from '@solar-icons/react/line-duotone/hand-shake';
import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { creditInstrumentsApi, type CommitmentStatus, type CommitmentKind } from '@/lib/api/credit-instruments';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { commitmentLabels, CommitmentEntry } from './commitment-entry';
import { useCreditReferences } from './credit-controls';
import { TreasuryRegisterNavigation } from './treasury-register-navigation';

const statusLabels:Record<CommitmentStatus,string>={registered:'ثبت اولیه',active:'فعال',settled:'تسویه‌شده',released:'آزاد‌شده'};
export function CommitmentBadge({status}:{status:CommitmentStatus}){return <Badge tone={status==='active'?'primary':status==='settled'||status==='released'?'success':'neutral'}>{statusLabels[status]}</Badge>;}
export function CommitmentsView(){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const [kind,setKind]=useState(''),[due,setDue]=useState(''),[page,setPage]=useState(0),[creating,setCreating]=useState<CommitmentKind|null>(null);
  const date=journalDateToIso(due),query=new URLSearchParams({offset:String(page*50),limit:'51'});
  if(kind)query.set('kind',kind);
  if(date)query.set('due_through',date);
  const result=useResource(!due||date?`commitments:${id}:${query}`:null,(signal)=>creditInstrumentsApi.commitments(id,query,signal));
  const refs=useCreditReferences('');
  const base=`/companies/${id}/treasury`;
  const canCreate = can('treasury_commitments', 'create') && can('counterparties', 'view');
  if (creating && canCreate) return <CommitmentEntry kind={creating} onClose={() => setCreating(null)}
    onCreated={row => { setCreating(null); router.push(`${base}/commitments/${row.id}`); }} />;
  return <>
    <PageHeader title="تسهیلات و ضمانت‌نامه‌ها" icon={<BankIcon size={24}/>} actions={<>{canCreate&&<>{Object.entries(commitmentLabels).filter(([kind]) => kind !== 'loan' || can('bank_accounts', 'view')).map(([kind,label])=><Button key={kind} icon={<PlusIcon size={18}/>} onClick={()=>setCreating(kind as CommitmentKind)}>ثبت {label}</Button>)}</>}</>}/>
    <TreasuryRegisterNavigation current="commitments" />
    <Panel className="grid gap-4">
      <Table stickyFirstColumn caption="تسهیلات و ضمانت‌نامه‌ها"
        statistics={{ page: true, loading: result.loading, error: result.error, metrics: [
          { label: 'تعداد تعهدات', kind: 'count', icon: HandshakeIcon },
          { label: 'تعهدات فعال', kind: 'count', icon: ShieldCheckIcon, group: 'active' },
          { label: 'در انتظار فعال‌سازی', kind: 'count', icon: ClockIcon, group: 'registered' },
          { label: 'مبلغ تعهدات فعال', kind: 'sum', icon: CoinsIcon, group: 'active' },
        ] }} className="[&_table]:min-w-[700px]" serverFilters={{
        1: { value: commitmentLabels[kind as keyof typeof commitmentLabels] ?? '', options: Object.values(commitmentLabels), onChange: value => { setKind(Object.entries(commitmentLabels).find(([, label]) => label === value)?.[0] ?? ''); setPage(0); } },
        3: { condition: { query: due, operator: 'max' }, maximumOnly: true, onConditionChange: filter => { setDue(filter.query); setPage(0); }, validate: filter => filter.query && !journalDateToIso(filter.query) ? 'تاریخ معتبر وارد کنید.' : undefined },
      }} emptyContent={result.loading ? <SkeletonRows/> : result.error ? <ErrorState message={errorMessage(result.error)} action={<Button onClick={result.reload}>تلاش مجدد</Button>}/> : <EmptyState icon={<BankIcon size={40}/>} title={kind || due ? 'تعهدی مطابق فیلتر یافت نشد' : 'تعهدی ثبت نشده است'}/>}><THead><tr><TH>مرجع</TH><TH>نوع</TH><TH>طرف حساب</TH><TH type="date">سررسید</TH><TH>مبلغ</TH><TH>وضعیت</TH></tr></THead><tbody>{(result.data??[]).slice(0,50).map(row=><TR key={row.id} statistics={{ groups: [row.status], amountIrr: row.amount_irr }} detail={`${base}/commitments/${row.id}`}><TD><TableDataLink href={`${base}/commitments/${row.id}`}>{row.reference}</TableDataLink></TD><TD>{commitmentLabels[row.kind]}</TD><TD>{refs.parties.data?.find(p=>p.id===row.counterparty_id)?.name??'—'}</TD><TD>{formatDate(row.maturity_date)}</TD><TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD><TD value={statusLabels[row.status]}><CommitmentBadge status={row.status}/></TD></TR>)}</tbody></Table>
      {(page>0||(result.data?.length??0)>50)&&<nav className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={()=>setPage(page-1)}>قبلی</Button><Button variant="secondary" disabled={(result.data?.length??0)<=50} onClick={()=>setPage(page+1)}>بعدی</Button></nav>}
    </Panel>
  </>;
}
