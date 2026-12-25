'use client';
import { useState } from 'react';
import { PercentIcon } from '@phosphor-icons/react/dist/csr/Percent';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { DialogPresence, ConfirmDialog,Dialog } from '@/components/ui/dialog';
import { TextField,TextAreaField,FormMessage } from '@/components/ui/field';
import { AmountField } from '@/components/ui/amount-field';
import { SelectField } from '@/components/ui/selection';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TH,TD,THead,TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { masterApi, type MasterRecord } from '@/lib/api/master-data';
import { taxApi,type VatRule,type VatTreatment } from '@/lib/api/tax';
import type { OrderKind } from '@/lib/api/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { journalDateInput,journalDateToIso } from '@/lib/journal-format';
import { treatmentLabels,directionLabels,percent } from './tax-shared';

export function VatRulesView({ item }: { item?: MasterRecord } = {}){
  const {company:{company_id:id},can}=useCompany(),toast=useToast();
  const [editing,setEditing]=useState<{rule?:VatRule}|null>(null),[viewing,setViewing]=useState<VatRule|null>(null),[approving,setApproving]=useState<VatRule|null>(null);
  const items=useResource(!item&&can('items','view')?`tax-items:${id}`:null,signal=>masterApi.list(id,'item',signal));
  const permitted = can('tax', 'view') && can('items', 'view');
  const rules = useResource(permitted ? `vat-rules:${id}:${item?.id ?? 'all'}` : null, async signal => {
    if (!item) return taxApi.allRules(id, signal);
    const [purchase, sale] = await Promise.all([
      taxApi.rules(id, item.id, 'purchase', signal), taxApi.rules(id, item.id, 'sale', signal),
    ]);
    return [...purchase, ...sale];
  });
  const choices = item ? [item] : items.data ?? [];
  const activeItem=(row:VatRule)=>choices.some(item=>item.id===row.item_id&&item.is_active);
  const samePeriod=(a:VatRule,b:VatRule)=>a.item_id===b.item_id&&a.direction===b.direction&&a.effective_from===b.effective_from;
  const form=useFormSubmit('vat-approve');
  const latest=(rules.data??[]).filter((row,index,list)=>list.findIndex(other=>samePeriod(other,row))===index);
  const approved=(rules.data??[]).filter((row,index,list)=>row.approval&&list.findIndex(other=>other.approval&&samePeriod(other,row))===index);
  async function approve(){if(!approving)return;const result=await form.submit(()=>taxApi.approveRule(id,approving));if(result){setApproving(null);rules.reload();toast.success('نسخه قاعده مالیات تأیید شد.');}}
  const createAction = choices.some(row=>row.is_active)&&can('tax','create')&&!rules.loading&&!rules.error
    ? <Button onClick={()=>setEditing({})}>ثبت دوره جدید</Button> : null;
  return <>{item ? createAction : <PageHeader icon={<PercentIcon size={24}/>} title="نرخ‌ها و معافیت‌های ارزش افزوده" actions={createAction}/> }
    <Panel className="grid gap-3">
    {!can('items','view')?<ErrorState message="مجوز مشاهده کالا لازم است."/>:items.error?<ErrorState message={errorMessage(items.error)} action={<Button onClick={items.reload}>تلاش مجدد</Button>}/>:items.loading||rules.loading?<SkeletonRows/>:rules.error?<ErrorState message={errorMessage(rules.error)} action={<Button onClick={rules.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption="قواعد مالیاتی" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<PercentIcon size={40}/>} title="قاعده‌ای ثبت نشده است"/>}><THead><tr>{!item&&<TH type="options">کالا</TH>}<TH>جهت معامله</TH><TH>نسخه</TH><TH type="date">از تاریخ</TH><TH type="date">تا تاریخ</TH><TH>وضعیت مالیاتی</TH><TH>نرخ</TH><TH>مرجع</TH><TH>وضعیت تأیید</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{rules.data?.length ? rules.data.map(row=><TR key={row.id} detail={() => setViewing(row)}>{!item&&<TD>{choices.find(item=>item.id===row.item_id)?.name??row.item_id}</TD>}<TD>{directionLabels[row.direction]}</TD><TD><TableDataButton onClick={()=>setViewing(row)}>نسخه {toPersianDigits(String(row.version))}</TableDataButton></TD><TD>{formatDate(row.effective_from)}</TD><TD>{formatDate(row.effective_through)}</TD><TD>{treatmentLabels[row.treatment]}</TD><TD>{percent(row.rate_percent)}</TD><TD>{row.source_reference}</TD><TD><Badge tone={approved.some(value=>value.id===row.id)?'success':row.approval?'neutral':'warning'}>{approved.some(value=>value.id===row.id)?'تأیید‌شده':row.approval?'نسخه پیشین':'پیش‌نویس'}</Badge></TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${choices.find(item=>item.id===row.item_id)?.name??row.item_id}، نسخه ${toPersianDigits(String(row.version))}`} actions={[...(activeItem(row)&&latest.some(value=>value.id===row.id)&&can('tax','edit') ? [{ id: 'edit', label: "اصلاح نسخه", onSelect: ()=>setEditing({rule:row}) }] : []), ...(activeItem(row)&&!row.approval&&can('tax','approve')&&!approved.some(value=>samePeriod(value,row)&&value.version>row.version) ? [{ id: 'approve', label: "تأیید", onSelect: ()=>setApproving(row) }] : [])]}/></TD></TR>) : null}</tbody></Table>}
    </Panel>
    <DialogPresence>{editing&&<RuleDialog items={choices} fixedItem={item?.id} previous={editing.rule} onClose={()=>setEditing(null)} onSaved={()=>{setEditing(null);rules.reload();toast.success('نسخه قاعده مالیاتی ثبت شد.');}}/>}</DialogPresence>
    <DialogPresence>{viewing&&<Dialog open title="جزئیات نسخه قاعده مالیات" onClose={()=>setViewing(null)}><RuleDetails rule={viewing}/></Dialog>}</DialogPresence>
    <DialogPresence>{approving&&<ConfirmDialog open title="تأیید نسخه قاعده مالیات" description={<RuleDetails rule={approving}/>} confirmLabel="تأیید نسخه" busy={form.busy} error={form.formError} onCancel={()=>{setApproving(null);form.clearErrors();}} onConfirm={approve}/>}</DialogPresence>
  </>;
}

function RuleDetails({rule}:{rule:VatRule}){
  return <dl className="grid gap-3 sm:grid-cols-2">{[['نسخه',toPersianDigits(String(rule.version))],['جهت',directionLabels[rule.direction]],['تاریخ شروع',formatDate(rule.effective_from)],['تاریخ پایان',formatDate(rule.effective_through)],['وضعیت',treatmentLabels[rule.treatment]],['نرخ',percent(rule.rate_percent)],['مرجع صادر‌کننده',rule.source_authority],['شناسه مرجع',rule.source_reference],['تاریخ صدور مرجع',formatDate(rule.source_issued_on)],['مدرک دامنه کاربرد',rule.scope_evidence]].map(([label,value])=><div key={label} className="grid gap-1"><dt className="text-sm text-muted">{label}</dt><dd className="wrap-anywhere">{value}</dd></div>)}</dl>;
}

function RuleDialog({items,fixedItem,previous,onClose,onSaved}:{fixedItem?:string;items:{id:string;name:string;code:string;is_active:boolean}[];previous?:VatRule;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany(),{period}=useCompanyPeriod();
  const [item,setItem]=useState(previous?.item_id??fixedItem??''),[direction,setDirection]=useState<OrderKind>(previous?.direction??'sale');
  const [from,setFrom]=useState(previous?journalDateInput(previous.effective_from):journalDateInput()),[through,setThrough]=useState(previous?journalDateInput(previous.effective_through):period?journalDateInput(period.end_date):journalDateInput());
  const [treatment,setTreatment]=useState<VatTreatment>(previous?.treatment??'taxable'),[rate,setRate]=useState(previous?.rate_percent??''),[authority,setAuthority]=useState(previous?.source_authority??''),[reference,setReference]=useState(previous?.source_reference??''),[issued,setIssued]=useState(previous?journalDateInput(previous.source_issued_on):''),[evidence,setEvidence]=useState(previous?.scope_evidence??'');
  const form=useFormSubmit('vat-rule');
  async function save(){
    const start=journalDateToIso(from),end=journalDateToIso(through),issue=journalDateToIso(issued),errors:Record<string,string>={};
    if(!item)errors.item='کالا را انتخاب کنید.';
    if(!start)errors.effective_from='تاریخ معتبر وارد کنید.';if(!end||!start||end<start)errors.effective_through='تاریخ معتبر وارد کنید.';if(!issue)errors.source_issued_on='تاریخ معتبر وارد کنید.';
    const current=treatment==='taxable'?rate:'0';
    if(!/^\d{1,3}(?:\.\d{1,4})?$/.test(current)||Number(current)>100||(treatment==='taxable'&&Number(current)<=0))errors.rate_percent='نرخ معتبر بین صفر و صد وارد کنید.';
    if(!authority.trim())errors.source_authority='مرجع صادر‌کننده الزامی است.';if(!reference.trim())errors.source_reference='شناسه مرجع الزامی است.';if(!evidence.trim())errors.scope_evidence='مدرک دامنه کاربرد الزامی است.';
    if(!start||!end||!issue||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>taxApi.reviseRule(id,item,direction,{previous_version:previous?.version??0,effective_from:start,effective_through:end,treatment,rate_percent:current,source_authority:authority,source_reference:reference,source_issued_on:issue,scope_evidence:evidence}));if(result)onSaved();
  }
  return <Dialog open title={previous?'اصلاح نسخه قاعده مالیات':'ثبت دوره اثر قاعده مالیات'} size="lg" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ذخیره نسخه</Button>}><div className="grid gap-3 sm:grid-cols-2">
    {!fixedItem&&<SelectField id="vat-rule-item" label="کالا" required disabled={!!previous} value={item} placeholder="انتخاب کالا" options={items.filter(row=>row.is_active||row.id===item).map(row=>({value:row.id,label:`${row.name} · ${row.code}`}))} onChange={event=>setItem(event.target.value)} error={form.fieldErrors.item}/>}
    <SelectField id="vat-rule-direction" label="جهت معامله" disabled={!!previous} value={direction} options={Object.entries(directionLabels).map(([value,label])=>({value,label}))} onChange={event=>setDirection(event.target.value as OrderKind)}/>
    <TextField id="vat-rule-effective_from" label="تاریخ شروع اثر (شمسی)" calendar ltr required readOnly={!!previous} value={from} onChange={event=>setFrom(event.target.value)} error={form.fieldErrors.effective_from}/>
    <TextField id="vat-rule-effective_through" label="تاریخ پایان اثر (شمسی)" calendar ltr required value={through} onChange={event=>setThrough(event.target.value)} error={form.fieldErrors.effective_through}/>
    <SelectField id="vat-rule-treatment" label="وضعیت مالیاتی" value={treatment} options={Object.entries(treatmentLabels).map(([value,label])=>({value,label}))} onChange={event=>setTreatment(event.target.value as VatTreatment)}/>
    <AmountField id="vat-rule-rate_percent" label="نرخ (درصد)" required value={treatment==='taxable'?rate:'0'} readOnly={treatment!=='taxable'} onValueChange={setRate} error={form.fieldErrors.rate_percent}/>
    <TextField id="vat-rule-source_authority" label="مرجع صادر‌کننده" required value={authority} maxLength={160} onChange={event=>setAuthority(event.target.value)} error={form.fieldErrors.source_authority}/>
    <TextField id="vat-rule-source_reference" label="شناسه و مرجع مستند" required value={reference} maxLength={240} onChange={event=>setReference(event.target.value)} error={form.fieldErrors.source_reference}/>
    <TextField id="vat-rule-source_issued_on" label="تاریخ صدور مرجع (شمسی)" calendar ltr required value={issued} onChange={event=>setIssued(event.target.value)} error={form.fieldErrors.source_issued_on}/>
    <div className="sm:col-span-2"><TextAreaField id="vat-rule-scope_evidence" label="مدرک و دامنه کاربرد مصوبه" required value={evidence} maxLength={500} onChange={event=>setEvidence(event.target.value)} error={form.fieldErrors.scope_evidence}/><FormMessage>{form.formError}</FormMessage></div>
  </div></Dialog>;
}
