'use client';
import { useState } from 'react';
import { ViewTabs } from '@/components/ui/choice-field';
import { PercentIcon } from '@phosphor-icons/react/dist/csr/Percent';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { DialogPresence, ConfirmDialog,Dialog } from '@/components/ui/dialog';
import { TextField,TextAreaField,FormMessage } from '@/components/ui/field';
import { AmountField } from '@/components/ui/amount-field';
import { SelectField } from '@/components/ui/selection';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TH,TD,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { masterApi } from '@/lib/api/master-data';
import { taxApi,type VatRule,type VatTreatment } from '@/lib/api/tax';
import type { OrderKind } from '@/lib/api/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { journalDateInput,journalDateToIso } from '@/lib/journal-format';
import { treatmentLabels,directionLabels,percent } from './tax-shared';

export function VatRulesView(){
  const {company:{company_id:id},can}=useCompany(),toast=useToast();
  const [item,setItem]=useState(''),[direction,setDirection]=useState<OrderKind>('sale');
  const [editing,setEditing]=useState<{rule?:VatRule}|null>(null),[viewing,setViewing]=useState<VatRule|null>(null),[approving,setApproving]=useState<VatRule|null>(null);
  const items=useResource(can('items','view')?`tax-items:${id}`:null,signal=>masterApi.list(id,'item',signal));
  const rules=useResource(item?`vat-rules:${id}:${item}:${direction}`:null,signal=>taxApi.rules(id,item,direction,signal));
  const selected=items.data?.find(row=>row.id===item);
  const form=useFormSubmit('vat-approve');
  const latest=(rules.data??[]).filter((row,index,list)=>list.findIndex(other=>other.effective_from===row.effective_from)===index);
  const approved=(rules.data??[]).filter((row,index,list)=>row.approval&&list.findIndex(other=>other.approval&&other.effective_from===row.effective_from)===index);
  async function approve(){if(!approving)return;const result=await form.submit(()=>taxApi.approveRule(id,approving));if(result){setApproving(null);rules.reload();toast.success('نسخه قاعده مالیات تأیید شد.');}}
  return <><PageHeader icon={<PercentIcon size={24}/>} title="نرخ‌ها و معافیت‌های ارزش افزوده"/>
    <Panel className="grid gap-3"><div className="grid gap-3 sm:grid-cols-2"><ViewTabs className="sm:col-span-full" label="جهت معامله" value={direction} options={Object.entries(directionLabels).map(([value,label])=>({value,label}))} onChange={value=>setDirection(value as OrderKind)}/>
    <SelectField id="vat-item" label="کالا" value={item} placeholder="انتخاب کالا" options={(items.data??[]).map(row=>({value:row.id,label:`${row.name} · ${row.code}`}))} onChange={event=>setItem(event.target.value)} /></div>
    {!can('items','view')&&<FormMessage tone="warning">برای انتخاب کالا، دسترسی مشاهده کالا لازم است.</FormMessage>}{items.loading&&<SkeletonRows rows={1}/>} {!!items.error&&<ErrorState message={errorMessage(items.error)} action={<Button onClick={items.reload}>تلاش مجدد</Button>}/>}</Panel>
    <Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>دوره‌های اثر و نسخه‌های قاعده</PanelTitle>{selected?.is_active&&can('tax','create')&&!rules.loading&&!rules.error&&<Button onClick={()=>setEditing({})}>ثبت دوره جدید</Button>}</div>
    {!item?<EmptyState icon={<PercentIcon size={40} weight="duotone"/>} title="ابتدا کالا را انتخاب کنید"/>:rules.loading?<SkeletonRows/>:rules.error?<ErrorState message={errorMessage(rules.error)} action={<Button onClick={rules.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption="قواعد مالیاتی" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<PercentIcon size={40} weight="duotone"/>} title="برای این کالا قاعده‌ای ثبت نشده است"/>}><THead><tr><TH>دوره و نسخه</TH><TH>وضعیت مالیاتی</TH><TH>نرخ</TH><TH>مرجع</TH><TH>وضعیت تأیید</TH><TH>عملیات</TH></tr></THead><tbody>{rules.data?.length ? rules.data.map(row=><TR key={row.id}><TD><Button variant="ghost" onClick={()=>setViewing(row)}>نسخه {toPersianDigits(String(row.version))}</Button><p className="text-xs text-muted">{formatDate(row.effective_from)} – {formatDate(row.effective_through)}</p></TD><TD>{treatmentLabels[row.treatment]}</TD><TD>{percent(row.rate_percent)}</TD><TD>{row.source_reference}</TD><TD><Badge tone={approved.some(value=>value.id===row.id)?'success':row.approval?'neutral':'warning'}>{approved.some(value=>value.id===row.id)?'تأیید‌شده':row.approval?'نسخه پیشین':'پیش‌نویس'}</Badge></TD><TD><div className="flex flex-wrap gap-1">{selected?.is_active&&latest.some(value=>value.id===row.id)&&can('tax','edit')&&<Button variant="secondary" onClick={()=>setEditing({rule:row})}>اصلاح نسخه</Button>}{selected?.is_active&&!row.approval&&can('tax','approve')&&!approved.some(value=>value.effective_from===row.effective_from&&value.version>row.version)&&<Button variant="secondary" onClick={()=>setApproving(row)}>تأیید</Button>}</div></TD></TR>) : null}</tbody></Table>}
    </Panel>
    <DialogPresence>{editing&&item&&<RuleDialog item={item} direction={direction} previous={editing.rule} onClose={()=>setEditing(null)} onSaved={()=>{setEditing(null);rules.reload();toast.success('نسخه قاعده مالیاتی ثبت شد.');}}/>}</DialogPresence>
    <DialogPresence>{viewing&&<Dialog open title="جزئیات نسخه قاعده مالیات" onClose={()=>setViewing(null)}><RuleDetails rule={viewing}/></Dialog>}</DialogPresence>
    <DialogPresence>{approving&&<ConfirmDialog open title="تأیید نسخه قاعده مالیات" description={<RuleDetails rule={approving}/>} confirmLabel="تأیید نسخه" busy={form.busy} error={form.formError} onCancel={()=>{setApproving(null);form.clearErrors();}} onConfirm={approve}/>}</DialogPresence>
  </>;
}

function RuleDetails({rule}:{rule:VatRule}){
  return <dl className="grid gap-3 sm:grid-cols-2">{[['نسخه',toPersianDigits(String(rule.version))],['جهت',directionLabels[rule.direction]],['تاریخ شروع',formatDate(rule.effective_from)],['تاریخ پایان',formatDate(rule.effective_through)],['وضعیت',treatmentLabels[rule.treatment]],['نرخ',percent(rule.rate_percent)],['مرجع صادر‌کننده',rule.source_authority],['شناسه مرجع',rule.source_reference],['تاریخ صدور مرجع',formatDate(rule.source_issued_on)],['مدرک دامنه کاربرد',rule.scope_evidence]].map(([label,value])=><div key={label} className="grid gap-1"><dt className="text-sm text-muted">{label}</dt><dd className="wrap-anywhere">{value}</dd></div>)}</dl>;
}

function RuleDialog({item,direction,previous,onClose,onSaved}:{item:string;direction:OrderKind;previous?:VatRule;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany(),{period}=useCompanyPeriod();
  const [from,setFrom]=useState(previous?journalDateInput(previous.effective_from):journalDateInput()),[through,setThrough]=useState(previous?journalDateInput(previous.effective_through):period?journalDateInput(period.end_date):journalDateInput());
  const [treatment,setTreatment]=useState<VatTreatment>(previous?.treatment??'taxable'),[rate,setRate]=useState(previous?.rate_percent??''),[authority,setAuthority]=useState(previous?.source_authority??''),[reference,setReference]=useState(previous?.source_reference??''),[issued,setIssued]=useState(previous?journalDateInput(previous.source_issued_on):''),[evidence,setEvidence]=useState(previous?.scope_evidence??'');
  const form=useFormSubmit('vat-rule');
  async function save(){
    const start=journalDateToIso(from),end=journalDateToIso(through),issue=journalDateToIso(issued),errors:Record<string,string>={};
    if(!start)errors.effective_from='تاریخ معتبر وارد کنید.';if(!end||!start||end<start)errors.effective_through='تاریخ معتبر وارد کنید.';if(!issue)errors.source_issued_on='تاریخ معتبر وارد کنید.';
    const current=treatment==='taxable'?rate:'0';
    if(!/^\d{1,3}(?:\.\d{1,4})?$/.test(current)||Number(current)>100||(treatment==='taxable'&&Number(current)<=0))errors.rate_percent='نرخ معتبر بین صفر و صد وارد کنید.';
    if(!authority.trim())errors.source_authority='مرجع صادر‌کننده الزامی است.';if(!reference.trim())errors.source_reference='شناسه مرجع الزامی است.';if(!evidence.trim())errors.scope_evidence='مدرک دامنه کاربرد الزامی است.';
    if(!start||!end||!issue||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>taxApi.reviseRule(id,item,direction,{previous_version:previous?.version??0,effective_from:start,effective_through:end,treatment,rate_percent:current,source_authority:authority,source_reference:reference,source_issued_on:issue,scope_evidence:evidence}));if(result)onSaved();
  }
  return <Dialog open title={previous?'اصلاح نسخه قاعده مالیات':'ثبت دوره اثر قاعده مالیات'} size="lg" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ذخیره نسخه</Button>}><div className="grid gap-3 sm:grid-cols-2">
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
