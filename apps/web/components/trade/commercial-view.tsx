'use client';

import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';
import { InfiniteIcon as InfinityIcon } from '@solar-icons/react/linear/infinite';
import { UsersGroupTwoRoundedIcon as UsersIcon } from '@solar-icons/react/line-duotone/users-group-two-rounded';
import { TagIcon } from '@solar-icons/react/line-duotone/tag';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { CommissionTermDialog } from './commission-panels';
import { commercialApi, type Contract } from '@/lib/api/commercial';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

export function CommercialView() {
  const {company:{company_id:id},can}=useCompany();
  const [adding,setAdding]=useState(false);
  const [commission,setCommission]=useState<Contract|null>(null);
  const permitted=can('counterparties','view');
  const references=useResource(permitted?`commercial-reference:${id}:counterparty`:null,(signal)=>masterApi.list(id,'counterparty',signal));
  const contracts=useResource(permitted?`contracts:${id}`:null,(signal)=>commercialApi.contracts(id,'',signal));
  const allowed=can('commercial_contracts','create');
  const referenceLabel=(key:string)=>{const row=references.data?.find(row=>row.id===key);return row?`${row.name} · ${row.code}`:key;};
  const create = permitted && allowed && !references.loading && !references.error && !contracts.loading && !contracts.error
    ? <Button onClick={() => setAdding(true)}>ثبت قرارداد</Button> : null;
  return <>
    <PageHeader icon={<TagIcon size={24}/>} title="قراردادها" actions={create} />
    <Panel className="flex flex-col gap-4">
      {!permitted?<ErrorState message="مجوز مشاهده اطلاعات پایه لازم است."/>:references.error?<ErrorState message={errorMessage(references.error)}/>:references.loading||contracts.loading?<SkeletonRows/>:contracts.error?<ErrorState message={errorMessage(contracts.error)} action={<Button variant="secondary" onClick={contracts.reload}>تلاش دوباره</Button>}/>:<>
        <Table stickyFirstColumn caption="قرارداد‌های طرف حساب"
        statistics={{ metrics: [
          { label: 'تعداد قراردادها', kind: 'count', icon: FileTextIcon },
          { label: 'فعال', kind: 'count', icon: CheckCircleIcon, group: 'active' },
          { label: 'بدون تاریخ پایان', kind: 'count', icon: InfinityIcon, group: 'openEnded' },
          { label: 'طرف‌های حساب', kind: 'distinct', icon: UsersIcon, by: 'party' },
        ] }} emptyContent={<EmptyState icon={<TagIcon size={40} />} title="رکوردی ثبت نشده است"/>}><THead><tr><TH type="options">طرف حساب</TH><TH>نوع</TH><TH>از تاریخ</TH><TH>تا تاریخ</TH><TH>شرایط</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{contracts.data?.map((row)=><TR key={row.id} statistics={{ groups: [row.status, row.valid_to ? 'dated' : 'openEnded'], ids: { party: row.counterparty_id } }}><TD>{referenceLabel(row.counterparty_id)}</TD><TD>{row.contract_kind}</TD><TD>{formatDate(row.valid_from)}</TD><TD>{row.valid_to?formatDate(row.valid_to):'بدون پایان'}</TD><TD><dl className="space-y-1">{Object.entries(row.terms).map(([key,value])=><div key={key}><dt className="text-muted">{key==='description'?'شرح':key}</dt><dd className="wrap-anywhere">{typeof value==='string'?value:JSON.stringify(value)}</dd></div>)}</dl></TD><TD>{row.status==='active'?'فعال':row.status}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${referenceLabel(row.counterparty_id)}`} actions={[...(can('sales_commissions', 'approve')&&can('chart_of_accounts','view') ? [{ id: 'commission', label: "شرایط پورسانت", onSelect: ()=>setCommission(row) }] : [])]}/></TD></TR>)}</tbody></Table>
      </>}
    </Panel>
    <DialogPresence>{commission?<CommissionTermDialog contract={commission} onClose={()=>setCommission(null)}/>:null}</DialogPresence>
    <DialogPresence>{adding?<CommercialEditor references={references.data??[]} onClose={()=>setAdding(false)} onSaved={()=>{setAdding(false);contracts.reload();}}/>:null}</DialogPresence>
  </>;
}

function CommercialEditor({references,onClose,onSaved}:{references:{id:string;name:string;code:string;is_active:boolean}[];onClose:()=>void;onSaved:()=>void}) {
  const {company:{company_id:id}}=useCompany();
  const [reference,setReference]=useState('');
  const [from,setFrom]=useState(journalDateInput);
  const [to,setTo]=useState('');
  const [group,setGroup]=useState('');
  const [terms,setTerms]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('commercial');
  async function save(){
    if(!reference)return reject({reference:'مورد را انتخاب کنید.'});
    const valid_from=journalDateToIso(from),valid_to=to?journalDateToIso(to):null;
    if(!valid_from||(to&&!valid_to))return reject({valid_from:'تاریخ اعتبار را بررسی کنید.'});
    const validity={valid_from,valid_to};
    if(!group.trim()||!terms.trim())return reject({contract_kind:'نوع و شرح قرارداد را وارد کنید.'});
    const saved=await submit(()=>commercialApi.createContract(id,{...validity,counterparty_id:reference,contract_kind:group.trim(),terms:{description:terms.trim()}}));
    if(saved)onSaved();
  }
  return <Dialog open placement="end" title={'قرارداد‌ها'} onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت</Button>}>
    <div className="flex flex-col gap-3">
      <SelectField id="commercial-reference" label="طرف حساب" value={reference} required placeholder="انتخاب" options={references.filter(row=>row.is_active).map(row=>({value:row.id,label:`${row.name} · ${row.code}`}))} onChange={event=>setReference(event.target.value)} error={fieldErrors.reference}/>
      <TextField id="commercial-valid_from" label="اعتبار از (شمسی)" calendar required ltr value={from} onChange={(e)=>setFrom(e.target.value)} error={fieldErrors.valid_from}/>
      <TextField id="commercial-valid_to" label="اعتبار تا (شمسی)" calendar ltr value={to} onChange={(e)=>setTo(e.target.value)} error={fieldErrors.valid_to}/>
      <TextField id="commercial-contract_kind" label="نوع قرارداد" required value={group} onChange={(e)=>setGroup(e.target.value)} error={fieldErrors.contract_kind}/>
      <TextField id="commercial-terms" label="شرح شرایط قرارداد" required value={terms} onChange={(e)=>setTerms(e.target.value)} error={fieldErrors.terms}/>
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
