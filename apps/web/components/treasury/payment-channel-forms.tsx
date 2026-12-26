'use client';

import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { CardIcon } from '@solar-icons/react/bold-duotone/card';
import { TreasuryEntry } from './treasury-entry';
import { TreasurySummary } from './treasury-summary';
import { FormMessage, TextField, TextAreaField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { AmountField } from '@/components/ui/amount-field';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { chartApi } from '@/lib/api/chart';
import { journalsApi } from '@/lib/api/journals';
import { paymentChannelsApi, type ChannelKind, type ChannelReceipt, type PaymentChannel } from '@/lib/api/payment-channels';
import { treasuryDocumentsApi, type ChannelEventKind, type DocumentInput, type TreasuryDocument } from '@/lib/api/treasury-documents';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { adjustmentAccounts, treasuryDocumentLabels } from './cash-operation-types';
import { positiveRial, wholeRial, useCreditReferences } from './credit-controls';

export function PaymentChannelEntry({channels,onClose,onCreated}:{channels:PaymentChannel[];onClose:()=>void;onCreated:(record:PaymentChannel)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [kind,setKind]=useState<ChannelKind>('pos'),[branch,setBranch]=useState(''),[code,setCode]=useState(''),[name,setName]=useState(''),[account,setAccount]=useState('');
  const refs=useCreditReferences(branch);
  const chart=useResource(`treasury-chart:${id}`,(signal)=>chartApi.accounts(id,{signal}));
  const roles=useResource(`treasury-roles:${id}`,(signal)=>chartApi.roles(id,{signal}));
  const occupied=new Set([...channels.map(row=>row.clearing_account_id),...(roles.data??[]).map(row=>row.account_id)]);
  const accounts=(chart.data??[]).filter(row=>row.is_active&&row.level==='subsidiary'&&row.code.startsWith('1')&&row.normal_balance==='debit'&&!row.detail1?.required&&!row.detail2?.required&&!occupied.has(row.id));
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('channel-create'),toast=useToast();
  async function save(){
    const errors:Record<string,string>={};
    if(refs.branchRequired&&!branch)errors.branch_id='شعبه را انتخاب کنید.';
    if(!code.trim())errors.code='کد را وارد کنید.';
    else if (channels.some(row => row.code === code.trim())) errors.code = 'این کد کانال قبلاً ثبت شده است.';
    if(!name.trim())errors.name='نام را وارد کنید.';
    if(!accounts.some(row => row.id === account))errors.clearing_account_id='حساب واسط را انتخاب کنید.';
    if(Object.keys(errors).length){reject(errors);return;}
    const row=await submit(()=>paymentChannelsApi.create(id,{kind,branch_id:branch||null,code:code.trim(),name:name.trim(),clearing_account_id:account}));
    if(row){toast.success('کانال دریافت ثبت شد.');onCreated(row);}
  }
  return <TreasuryEntry id="channel-create" title="ثبت کانال دریافت" icon={<CardIcon size={24}/>}
    busy={busy} disabled={chart.loading || roles.loading || Boolean(chart.error || roles.error)}
    onClose={onClose} save={save} submitLabel="ثبت کانال" summaryLabel="خلاصهٔ کانال"
    summary={<div className="grid gap-2 wrap-anywhere">
      <span className="font-medium">{name.trim() || 'نام کانال'}</span>
      <span className="text-sm text-muted">{accounts.find(row => row.id === account)?.title ?? 'حساب واسط را انتخاب کنید.'}</span>
    </div>}>
    <div className="grid min-w-0 gap-3 sm:grid-cols-2">
      <SelectField id="channel-create-kind" label="نوع کانال" required value={kind} options={[{value:'pos',label:'کارت‌خوان'},{value:'gateway',label:'درگاه پرداخت'}]} onChange={event=>setKind(event.target.value as ChannelKind)}/>
      <SelectField id="channel-create-branch_id" label="شعبه" required={refs.branchRequired} value={branch} options={refs.branchOptions} onChange={event=>setBranch(event.target.value)} error={fieldErrors.branch_id}/>
      <TextField id="channel-create-code" label="کد کانال" required maxLength={40} ltr value={code} onChange={event=>setCode(event.target.value)} error={fieldErrors.code}/>
      <TextField id="channel-create-name" label="نام کانال" required maxLength={120} value={name} onChange={event=>setName(event.target.value)} error={fieldErrors.name}/>
      <SelectField id="channel-create-clearing_account_id" label="حساب واسط اختصاصی" required placeholder="انتخاب حساب معین" value={account} options={accounts.map(row=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={event=>setAccount(event.target.value)} error={fieldErrors.clearing_account_id}/>
      {!accounts.length&&!chart.loading&&!roles.loading&&!chart.error&&!roles.error&&<div className="grid gap-2 text-sm"><p>برای کانال، یک حساب معین فعال با ماهیت بدهکار و بدون نقش عملیاتی لازم است.</p>{can('chart_of_accounts','create')&&<ButtonLink className="justify-self-start" href={`/companies/${id}/settings/chart-of-accounts`}>سرفصل حساب‌ها</ButtonLink>}</div>}
      {Boolean(chart.error||roles.error)&&<FormMessage>{errorMessage(chart.error||roles.error)}</FormMessage>}
      <FormMessage>{formError}</FormMessage>
    </div>
  </TreasuryEntry>;
}

export function ChannelReceiptEntry({channel,onClose,onCreated}:{channel:PaymentChannel;onClose:()=>void;onCreated:(receipt:ChannelReceipt)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [search,setSearch]=useState(''),[page,setPage]=useState(0),[journalId,setJournalId]=useState(''),[position,setPosition]=useState(''),[reference,setReference]=useState('');
  const journals=useResource(`channel-journal-search:${id}:${search}:${page}`,(signal)=>journalsApi.list(id,{status:'posted',search:search.trim(),offset:page*50,limit:51},signal));
  const chosen=useResource(journalId?`channel-journal:${id}:${journalId}`:null,(signal)=>journalsApi.get(id,journalId,signal));
  const candidates = (journals.data ?? []).slice(0,50).filter(row => row.branch_id === channel.branch_id &&
    !row.reversal_id && !row.reverses_id && (!row.currency_code || row.currency_code === 'IRR') &&
    row.lines.some(line => line.account_id === channel.clearing_account_id && line.side === 'debit'));
  const lines=chosen.data?.lines.filter(line=>line.account_id===channel.clearing_account_id&&line.side==='debit')??[];
  const selectedLine = lines.find(line => String(line.position) === position);
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('channel-receipt'),toast=useToast();
  async function save(){
    const journal = chosen.data, line = selectedLine;
    if (journal && (journal.status !== 'posted' || journal.branch_id !== channel.branch_id ||
        journal.reversal_id || journal.reverses_id || (journal.currency_code && journal.currency_code !== 'IRR'))) {
      return reject({journal_id: 'سند قطعی ریالی همین شعبه را انتخاب کنید.'});
    }
    if(!journal||!line||!reference.trim()){reject({...(!journal?{journal_id:'سند ثبت قطعی را انتخاب کنید.'}:{}),...(!line?{journal_position:'ردیف بدهکار حساب واسط را انتخاب کنید.'}:{}),...(!reference.trim()?{reference:'مرجع رسید را وارد کنید.'}:{})});return;}
    const row=await submit(()=>paymentChannelsApi.register(id,channel.id,{journal_id:journal.id,journal_version:journal.version,journal_position:line.position,reference:reference.trim()}));
    if(row){toast.success('رسید کانال به سند مرتبط شد.');onCreated(row);}
  }
  return <TreasuryEntry id="channel-receipt" title="ثبت رسید از سند حسابداری" icon={<CardIcon size={24}/>}
    busy={busy} disabled={chosen.loading || journals.loading} onClose={onClose} save={save}
    submitLabel="ثبت رسید" summaryLabel="خلاصهٔ رسید"
    summary={<TreasurySummary label="مبلغ رسید" amount={selectedLine?.amount_irr ?? null} details={[[ 'کانال', channel.name ]]}/>}>
    <div className="grid min-w-0 gap-3 sm:grid-cols-2">
      <TextField id="channel-journal-search" label="جست‌وجوی شماره یا شرح سند" value={search} onChange={event=>{setSearch(event.target.value);setPage(0);setJournalId('');setPosition('');}}/>
      <SelectField id="channel-receipt-journal_id" label="سند ثبت قطعی" required placeholder="انتخاب سند" value={journalId}
        options={candidates.map(row=>({value:row.id,label:`${row.number??row.provisional_number} · ${formatDate(row.document_date)} · ${row.description}`}))} onChange={event=>{setJournalId(event.target.value);setPosition('');}} error={fieldErrors.journal_id}/>
      {(page>0||(journals.data?.length??0)>50)&&<div className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={()=>{setPage(page-1);setJournalId('');setPosition('');}}>قبلی</Button><Button variant="secondary" disabled={(journals.data?.length??0)<=50} onClick={()=>{setPage(page+1);setJournalId('');setPosition('');}}>بعدی</Button></div>}
      {!journals.loading&&!candidates.length&&<p className="text-sm text-muted">در این صفحه سندی با ردیف بدهکار حساب واسط پیدا نشد.</p>}
      {chosen.data&&<><p className="text-sm text-muted">نسخهٔ {toPersianDigits(String(chosen.data.version))}</p>
        <SelectField id="channel-receipt-journal_position" label="ردیف سند" required placeholder="انتخاب ردیف" value={position} options={lines.map(line=>({value:String(line.position),label:`ردیف ${line.position} · ${formatOrderAmount(line.amount_irr)}`}))} onChange={event=>setPosition(event.target.value)} error={fieldErrors.journal_position}/></>}
      <TextField id="channel-receipt-reference" label="مرجع رسید" required maxLength={120} value={reference} onChange={event=>setReference(event.target.value)} error={fieldErrors.reference}/>
      {Boolean(journals.error||chosen.error)&&<FormMessage>{errorMessage(journals.error||chosen.error)}</FormMessage>}
      <FormMessage>{formError}</FormMessage>
    </div>
  </TreasuryEntry>;
}

export function ChannelOperationEntry({channel,kind,receipts,onClose,onCreated}:{channel:PaymentChannel;kind:ChannelEventKind;receipts:ChannelReceipt[];onClose:()=>void;onCreated:(record:TreasuryDocument)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [date,setDate]=useState(journalDateInput),[bank,setBank]=useState(''),[account,setAccount]=useState(''),[amount,setAmount]=useState(''),[fee,setFee]=useState('0'),[reference,setReference]=useState(''),[evidence,setEvidence]=useState('');
  const [allocations,setAllocations]=useState<Record<string,string>>({});
  const payout=kind==='channel_payout',overage=kind==='channel_overage',shortage=kind==='channel_shortage';
  const refs=useCreditReferences(channel.branch_id??'');
  const chart=useResource(!payout&&can('chart_of_accounts','view')?`treasury-chart:${id}`:null,(signal)=>chartApi.accounts(id,{signal}));
  const accounts = adjustmentAccounts(chart.data ?? [], shortage ? 'debit' : 'credit')
    .filter(row => !shortage || row.id !== channel.clearing_account_id);
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('channel-operation'),key=useTradeDraftRequestKey(),toast=useToast();
  const iso = journalDateToIso(date);
  const open = receipts.filter(row => !row.void_reason && positiveRial(row.unsettled_irr) && iso && row.receipt_date <= iso);
  const total = Object.values(allocations).every(value => !value || wholeRial(value))
    ? Object.values(allocations).reduce((sum,value) => sum + BigInt(value || '0'), 0n) : null;
  const gross = payout && positiveRial(amount) && wholeRial(fee) ? (BigInt(amount) + BigInt(fee)).toString() : null;
  async function save(){
    const errors: Record<string,string> = {};
    if(!iso)errors.document_date='تاریخ معتبر وارد کنید.';
    if(!shortage&&!refs.bankOptions.some(row => row.value === bank))errors.instrument_id='حساب بانکی را انتخاب کنید.';
    if(!payout&&!accounts.some(row => row.id === account))errors.counter_account_id='حساب تعدیل را انتخاب کنید.';
    if(!positiveRial(amount))errors.amount_irr='مبلغ مثبت ریالی وارد کنید.';
    if(payout&&!wholeRial(fee))errors.fee_irr='کارمزد را به ریال وارد کنید.';
    const allocated=Object.fromEntries(Object.entries(allocations).filter(([,value])=>positiveRial(value)));
    if(!overage){
      const expected=positiveRial(amount)&&(!payout||wholeRial(fee))?BigInt(amount)+BigInt(payout?fee:'0'):null;
      open.forEach((row, index) => {
        const value = allocations[row.id];
        if (value && (!wholeRial(value) || BigInt(value) > BigInt(row.unsettled_irr))) {
          errors[index === 0 ? 'allocations' : 'allocations.' + row.id] = 'مبلغ صحیح در محدودهٔ ماندهٔ رسید وارد کنید.';
        }
      });
      if (Object.keys(allocated).length > 200) errors.allocations = 'حداکثر ۲۰۰ رسید را تخصیص دهید.';
      else if (!errors.allocations && (expected === null || total !== expected || !Object.keys(allocated).length)) {
        errors.allocations = 'جمع تخصیص‌ها باید با مبلغ عملیات و کارمزد برابر باشد.';
      }
    }
    if(!reference.trim())errors.reference='مرجع عملیات را وارد کنید.';
    if(!evidence.trim())errors.evidence='مدرک عملیات را وارد کنید.';
    if(Object.keys(errors).length||!iso){reject(errors);return;}
    const body:DocumentInput={kind,scope_id:channel.id,branch_id:channel.branch_id,document_date:iso,reference:reference.trim(),evidence:evidence.trim(),amount_irr:amount,
      ...(!shortage?{instrument_id:bank}:{}),...(!payout?{counter_account_id:account}:{}),...(!overage?{allocations:allocated}:{}),...(payout?{fee_irr:fee}:{})};
    const row=await submit(()=>treasuryDocumentsApi.create(id,body,key(body)));
    if(row){toast.success('عملیات کانال ثبت اولیه شد.');onCreated(row);}
  }
  return <TreasuryEntry id="channel-operation" title={treasuryDocumentLabels[kind]} icon={<CardIcon size={24}/>}
    busy={busy} disabled={(!shortage && refs.banks.loading) || chart.loading} onClose={onClose} save={save} summaryLabel="خلاصهٔ عملیات"
    summary={<TreasurySummary label={payout ? 'واریز خالص' : 'مبلغ اختلاف'} amount={positiveRial(amount) ? amount : null}
      details={[
        ['کانال', channel.name],
        ...(payout ? [['مبلغ ناخالص', gross ? formatOrderAmount(gross) : '—'] as const] : []),
        ...(!overage ? [['جمع تخصیص', total === null ? '—' : formatOrderAmount(total.toString())] as const] : []),
      ]}/>}>
    <div className="grid min-w-0 gap-3 sm:grid-cols-2">
      <TextField id="channel-operation-document_date" label="تاریخ عملیات (شمسی)" calendar ltr required value={date} onChange={event => {
        setDate(event.target.value);
        const next = journalDateToIso(event.target.value);
        if (next) setAllocations(current => Object.fromEntries(receipts.filter(row => row.receipt_date <= next && current[row.id])
          .map(row => [row.id, current[row.id]])));
      }} error={fieldErrors.document_date}/>
      {!shortage&&<SelectField id="channel-operation-instrument_id" label="حساب بانکی" required placeholder="انتخاب" value={bank} options={refs.bankOptions} onChange={event=>setBank(event.target.value)} error={fieldErrors.instrument_id}/>}
      {!payout&&<SelectField id="channel-operation-counter_account_id" label="حساب تعدیل" required placeholder="انتخاب حساب معین" value={account} options={accounts.map(row=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={event=>setAccount(event.target.value)} error={fieldErrors.counter_account_id}/>}
      <AmountField id="channel-operation-amount_irr" label={payout?'واریز خالص (ریال)':'مبلغ اختلاف (ریال)'} required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr}/>
      {payout&&<AmountField id="channel-operation-fee_irr" label="کارمزد (ریال)" required value={fee} onValueChange={setFee} error={fieldErrors.fee_irr}/>}
      {!overage&&<section className="col-span-full grid gap-2">
        <h3 className="font-medium">رسید‌های قابل تخصیص</h3>

        {!open.length&&<p className="text-sm text-muted">تا تاریخ عملیات، رسید تسویه‌نشده‌ای در دسترس نیست.</p>}
        {open.map((row,index)=><AmountField key={row.id} id={index===0?'channel-operation-allocations':`channel-operation-allocations.${row.id}`} label={`${row.reference} · مانده ${formatOrderAmount(row.unsettled_irr)}`} value={allocations[row.id]??''} onValueChange={value=>setAllocations(current=>({...current,[row.id]:value}))} error={index===0?fieldErrors.allocations:fieldErrors['allocations.'+row.id]}/>)}
        {!open.length&&<FormMessage>{fieldErrors.allocations}</FormMessage>}
      </section>}
      <TextField id="channel-operation-reference" label="مرجع عملیات" required maxLength={120} value={reference} onChange={event=>setReference(event.target.value)} error={fieldErrors.reference}/>
      <TextAreaField id="channel-operation-evidence" label="مدرک عملیات" required maxLength={240} value={evidence} onChange={event=>setEvidence(event.target.value)} error={fieldErrors.evidence}/>
      {Boolean(chart.error || (!shortage && refs.banks.error)) && <FormMessage>{errorMessage(chart.error || refs.banks.error)}</FormMessage>}
      <FormMessage>{formError}</FormMessage>
    </div>
  </TreasuryEntry>;
}
