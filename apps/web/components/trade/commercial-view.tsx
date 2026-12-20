'use client';

import { TagIcon } from '@phosphor-icons/react/dist/csr/Tag';
import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { CommissionTermDialog } from './commission-panels';
import { accessApi } from '@/lib/api/access';
import { commercialApi, type Contract } from '@/lib/api/commercial';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

type Kind = 'contract' | 'price' | 'credit' | 'credit-group';
const labels = { contract: 'قراردادها', price: 'قیمت‌گذاری', credit: 'سقف اعتبار', 'credit-group':'سقف گروه اعتباری' };

export function CommercialView() {
  const {company:{company_id:id},can,access}=useCompany();
  const branchNames=useResource(can('branches','view')?`price-branches:${id}`:null,(signal)=>accessApi.listBranches(id,{signal}));
  const channelNames=useResource(can('dimensions','view')?`price-channels:${id}`:null,(signal)=>masterApi.list(id,'sales_channel',signal));
  const [kind,setKind]=useState<Kind>('contract');
  const [reference,setReference]=useState('');
  const [adding,setAdding]=useState(false);
  const [commission,setCommission]=useState<Contract|null>(null);
  const masterKind=kind==='price'?'item':'counterparty';
  const permitted=can(kind==='price'?'items':'counterparties','view');
  const references=useResource(permitted&&kind!=='credit-group'?`commercial-reference:${id}:${masterKind}`:null,(signal)=>masterApi.list(id,masterKind,signal));
  const contracts=useResource(reference&&kind==='contract'?`contracts:${id}:${reference}`:null,(signal)=>commercialApi.contracts(id,reference,signal));
  const prices=useResource(reference&&kind==='price'?`prices:${id}:${reference}`:null,(signal)=>commercialApi.prices(id,reference,signal));
  const credits=useResource(reference&&kind==='credit'?`credits:${id}:${reference}`:null,(signal)=>commercialApi.credits(id,reference,signal));
  const active=kind==='contract'?contracts:kind==='price'?prices:credits;
  const allowed=can('sales',kind==='credit'?'approve':'create');
  return <>
    <PageHeader icon={<TagIcon size={24}/>} title="شرایط تجاری"/>
    <Panel className="flex flex-col gap-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField id="commercial-kind" label="بخش" value={kind} options={Object.entries(labels).filter(([value])=>value!=='credit-group'||access?.branch_scope==='all').map(([value,label])=>({value,label}))} onChange={(event)=>{setKind(event.target.value as Kind);setReference('');}}/>
        {kind!=='credit-group'?<SelectField id="commercial-reference" label={kind==='price'?'کالا':'طرف حساب'} value={reference} placeholder="انتخاب" disabled={!permitted||references.loading} options={(references.data??[]).map((entry)=>({value:entry.id,label:entry.name}))} onChange={(event)=>setReference(event.target.value)}/>:null}
      </div>
      {kind==='credit-group'?<CreditGroupLimitsPanel/>:!permitted?<ErrorState message="مجوز مشاهده اطلاعات پایه لازم است."/>:references.error?<ErrorState message={errorMessage(references.error)}/>:!reference?<EmptyState icon={<TagIcon size={40} weight="duotone"/>} title="یک مورد را انتخاب کنید"/>:active.loading?<SkeletonRows/>:active.error?<ErrorState message={errorMessage(active.error)} action={<Button variant="secondary" onClick={active.reload}>تلاش دوباره</Button>}/>:<>
        {allowed?<Button className="self-end" onClick={()=>setAdding(true)}>ثبت {kind==='price'?'قیمت':kind==='credit'?'سقف اعتبار':'قرارداد'}</Button>:null}
        {kind==='contract'?<Table caption="قراردادهای طرف حساب" emptyContent={<EmptyState icon={<TagIcon size={40} weight="duotone" />} title="رکوردی ثبت نشده است"/>}><THead><tr><TH>نوع</TH><TH>از تاریخ</TH><TH>تا تاریخ</TH><TH>شرایط</TH><TH>وضعیت</TH><TH>پورسانت</TH></tr></THead><tbody>{contracts.data?.map((row)=><TR key={row.id}><TD>{row.contract_kind}</TD><TD>{formatDate(row.valid_from)}</TD><TD>{row.valid_to?formatDate(row.valid_to):'بدون پایان'}</TD><TD><dl className="space-y-1">{Object.entries(row.terms).map(([key,value])=><div key={key}><dt className="text-muted">{key==='description'?'شرح':key}</dt><dd className="wrap-anywhere">{typeof value==='string'?value:JSON.stringify(value)}</dd></div>)}</dl></TD><TD>{row.status==='active'?'فعال':row.status}</TD><TD>{can('sales','approve_commission')&&can('chart_of_accounts','view')?<Button variant="ghost" onClick={()=>setCommission(row)}>شرایط پورسانت</Button>:'—'}</TD></TR>)}</tbody></Table>:kind==='price'?<Table caption="قواعد قیمت" emptyContent={<EmptyState icon={<TagIcon size={40} weight="duotone" />} title="رکوردی ثبت نشده است"/>}><THead><tr><TH>گروه</TH><TH>شعبه</TH><TH>کانال فروش</TH><TH>قرارداد</TH><TH>حداقل مقدار</TH><TH>قیمت واحد</TH><TH>حداقل حاشیه سود واحد</TH><TH>از تاریخ</TH><TH>تا تاریخ</TH></tr></THead><tbody>{prices.data?.map((row)=><TR key={row.id}><TD>{row.price_group}</TD><TD>{row.branch_id?branchNames.data?.find((branch)=>branch.id===row.branch_id)?.name??'محدود':'همه'}</TD><TD>{row.sales_channel_id?channelNames.data?.find((channel)=>channel.id===row.sales_channel_id)?.name??'محدود':'همه'}</TD><TD>{row.contract_id?row.contract_id.slice(0,8):'عمومی'}</TD><TD>{formatOrderQuantity(row.min_quantity)}</TD><TD>{formatOrderAmount(row.unit_price_irr)}</TD><TD>{row.margin_floor_irr===null?'—':formatOrderAmount(row.margin_floor_irr)}</TD><TD>{formatDate(row.valid_from)}</TD><TD>{row.valid_to?formatDate(row.valid_to):'بدون پایان'}</TD></TR>)}</tbody></Table>:<Table caption="سوابق سقف اعتبار" emptyContent={<EmptyState icon={<TagIcon size={40} weight="duotone" />} title="رکوردی ثبت نشده است"/>}><THead><tr><TH>سقف اعتبار</TH><TH>از تاریخ</TH><TH>تا تاریخ</TH></tr></THead><tbody>{credits.data?.map((row)=><TR key={row.id}><TD>{formatOrderAmount(row.limit_irr)}</TD><TD>{formatDate(row.valid_from)}</TD><TD>{row.valid_to?formatDate(row.valid_to):'بدون پایان'}</TD></TR>)}</tbody></Table>}
      </>}
    </Panel>
    <DialogPresence>{commission?<CommissionTermDialog contract={commission} onClose={()=>setCommission(null)}/>:null}</DialogPresence>
    <DialogPresence>{adding&&kind!=='credit-group'?<CommercialEditor kind={kind} reference={reference} onClose={()=>setAdding(false)} onSaved={()=>{setAdding(false);active.reload();}}/>:null}</DialogPresence>
  </>;
}

function CommercialEditor({kind,reference,onClose,onSaved}:{kind:Exclude<Kind,'credit-group'>;reference:string;onClose:()=>void;onSaved:()=>void}) {
  const {company:{company_id:id},can,access}=useCompany();
  const [branch,setBranch]=useState('');
  const [channel,setChannel]=useState('');
  const [priceParty,setPriceParty]=useState('');
  const [priceContract,setPriceContract]=useState('');
  const priceParties=useResource(kind==='price'&&can('counterparties','view')?`price-parties:${id}`:null,(signal)=>masterApi.list(id,'counterparty',signal));
  const priceContracts=useResource(kind==='price'&&priceParty?`price-contracts:${id}:${priceParty}`:null,(signal)=>commercialApi.contracts(id,priceParty,signal));
  const branches=useResource(kind==='price'&&can('branches','view')?`price-editor-branches:${id}`:null,(signal)=>accessApi.listBranches(id,{signal}));
  const channels=useResource(kind==='price'&&can('dimensions','view')?`price-editor-channels:${id}`:null,(signal)=>masterApi.list(id,'sales_channel',signal));
  const [from,setFrom]=useState(journalDateInput);
  const [to,setTo]=useState('');
  const [group,setGroup]=useState('');
  const [terms,setTerms]=useState('');
  const [quantity,setQuantity]=useState('1');
  const [amount,setAmount]=useState('');
  const [floor,setFloor]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('commercial');
  async function save(){
    const valid_from=journalDateToIso(from),valid_to=to?journalDateToIso(to):null;
    if(!valid_from||(to&&!valid_to))return reject({valid_from:'تاریخ اعتبار را بررسی کنید.'});
    const validity={valid_from,valid_to};
    if(kind==='contract'){
      if(!group.trim()||!terms.trim())return reject({contract_kind:'نوع و شرح قرارداد را وارد کنید.'});
      const saved=await submit(()=>commercialApi.createContract(id,{...validity,counterparty_id:reference,contract_kind:group.trim(),terms:{description:terms.trim()}}));
      if(saved)onSaved();
      return;
    }
    const price=parseOrderDecimal(amount);
    if(price===null)return reject({amount:'مبلغ معتبر وارد کنید.'});
    if(kind==='credit'){
      const saved=await submit(()=>commercialApi.createCredit(id,{...validity,counterparty_id:reference,limit_irr:price}));
      if(saved)onSaved();
      return;
    }
    const minimum=parseOrderDecimal(quantity),margin=floor?parseOrderDecimal(floor):null;
    if(!group.trim()||!minimum||minimum==='0'||(floor&&margin===null))return reject({price_group:'گروه و مقادیر قیمت را بررسی کنید.'});
    if(priceParty&&!priceContract)return reject({contract_id:'قرارداد قیمت را انتخاب کنید.'});
    if(access?.branch_scope!=='all'&&!branch)return reject({branch_id:'شعبه را انتخاب کنید.'});
    const saved=await submit(()=>commercialApi.createPrice(id,{...validity,item_id:reference,branch_id:branch||null,sales_channel_id:channel||null,contract_id:priceContract||null,price_group:group.trim(),min_quantity:minimum,unit_price_irr:price,margin_floor_irr:margin}));
    if(saved)onSaved();
  }
  return <Dialog open placement="end" title={labels[kind]} onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت</Button>}>
    <div className="flex flex-col gap-3">
      <TextField id="commercial-valid_from" label="اعتبار از (شمسی)" calendar required ltr value={from} onChange={(e)=>setFrom(e.target.value)} error={fieldErrors.valid_from}/>
      <TextField id="commercial-valid_to" label="اعتبار تا (شمسی)" calendar ltr value={to} onChange={(e)=>setTo(e.target.value)} error={fieldErrors.valid_to}/>
      {kind!=='credit'?<TextField id={`commercial-${kind==='price'?'price_group':'contract_kind'}`} label={kind==='price'?'گروه قیمت':'نوع قرارداد'} required value={group} onChange={(e)=>setGroup(e.target.value)} error={fieldErrors.price_group??fieldErrors.contract_kind}/>:null}
      {kind==='contract'?<TextField id="commercial-terms" label="شرح شرایط قرارداد" required value={terms} onChange={(e)=>setTerms(e.target.value)} error={fieldErrors.terms}/>:<AmountField id="commercial-amount" label={kind==='price'?'قیمت واحد (ریال)':'سقف اعتبار (ریال)'} required value={amount} onValueChange={setAmount} error={fieldErrors.amount??fieldErrors.limit_irr??fieldErrors.unit_price_irr}/>}
      {kind==='price'?<>{can('counterparties','view')?<><SelectField id="commercial-price-party" label="طرف قرارداد قیمت" value={priceParty} options={[{value:'',label:'قیمت عمومی'},...(priceParties.data??[]).filter(row=>row.is_active).map(row=>({value:row.id,label:row.name}))]} onChange={e=>{setPriceParty(e.target.value);setPriceContract('');}}/>{priceParty?<SelectField id="commercial-contract_id" label="قرارداد قیمت" value={priceContract} required placeholder="انتخاب قرارداد" options={(priceContracts.data??[]).filter(row=>row.status==='active').map(row=>({value:row.id,label:`${row.contract_kind} · ${row.id.slice(0,8)}`}))} onChange={e=>setPriceContract(e.target.value)} error={fieldErrors.contract_id}/>:null}</>:null}{can('branches','view')?<SelectField id="commercial-branch_id" label="شعبه" required={access?.branch_scope!=='all'} value={branch} options={[{value:'',label:'همه شعب'},...(branches.data??[]).filter((row)=>row.is_active&&(access?.branch_scope==='all'||access?.branch_ids.includes(row.id))).map((row)=>({value:row.id,label:row.name}))]} onChange={(e)=>{setBranch(e.target.value);setChannel('');}} error={fieldErrors.branch_id}/>:null}{can('dimensions','view')?<SelectField id="commercial-sales_channel_id" label="کانال فروش" value={channel} options={[{value:'',label:'همه کانال‌ها'},...(channels.data??[]).filter((row)=>row.is_active&&(!row.branch_id||row.branch_id===branch)).map((row)=>({value:row.id,label:row.name}))]} onChange={(e)=>setChannel(e.target.value)} error={fieldErrors.sales_channel_id}/>:null}<TextField id="commercial-min_quantity" label="حداقل مقدار" required value={quantity} onChange={(e)=>setQuantity(e.target.value)} error={fieldErrors.min_quantity}/><AmountField id="commercial-margin_floor_irr" label="حداقل حاشیه سود واحد (ریال)" value={floor} onValueChange={setFloor} error={fieldErrors.margin_floor_irr}/></>:null}
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}

function CreditGroupLimitsPanel(){
  const {company:{company_id:id},can}=useCompany();
  const [adding,setAdding]=useState(false);
  const records=useResource(can('sales','view')?`credit-group-limits:${id}`:null,(signal)=>commercialApi.creditGroupLimits(id,signal));
  return <div className="space-y-3">
    {can('sales','approve')?<div className="flex justify-end"><Button onClick={()=>setAdding(true)}>ثبت سقف گروه</Button></div>:null}
    {records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)}/>:<Table caption="سقف‌های مستقل اعضای گروه اعتباری" emptyContent={<EmptyState icon={<TagIcon size={40} weight="duotone"/>} title="سقف گروهی ثبت نشده است"/>}><THead><tr><TH>گروه اعتباری</TH><TH>سقف هر مشتری</TH><TH>از تاریخ</TH><TH>تا تاریخ</TH></tr></THead><tbody>{records.data?.length ? records.data.map(row=><TR key={row.id}><TD>{row.credit_group}</TD><TD>{formatOrderAmount(row.limit_irr)}</TD><TD>{formatDate(row.valid_from)}</TD><TD>{row.valid_to?formatDate(row.valid_to):'بدون پایان'}</TD></TR>) : null}</tbody></Table>}
    <DialogPresence>{adding?<CreditGroupEditor onClose={()=>setAdding(false)} onSaved={()=>{setAdding(false);records.reload();}}/>:null}</DialogPresence>
  </div>;
}

function CreditGroupEditor({onClose,onSaved}:{onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [group,setGroup]=useState(''),[amount,setAmount]=useState(''),[from,setFrom]=useState(journalDateInput),[to,setTo]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('credit-group');
  async function save(){
    const valid_from=journalDateToIso(from),valid_to=to?journalDateToIso(to):null,value=parseOrderDecimal(amount);
    if(!group.trim()||!valid_from||(to&&!valid_to)||value===null)return reject({credit_group:'گروه، سقف و تاریخ اعتبار را بررسی کنید.'});
    const result=await submit(()=>commercialApi.createCreditGroupLimit(id,{credit_group:group.trim(),limit_irr:value,valid_from,valid_to}));
    if(result)onSaved();
  }
  return <Dialog open placement="end" title="ثبت سقف گروه اعتباری" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت سقف گروه</Button>}><div className="space-y-3">
    <TextField id="credit-group-credit_group" label="نام گروه اعتباری" required maxLength={40} value={group} onChange={e=>setGroup(e.target.value)} error={fieldErrors.credit_group}/>
    <AmountField id="credit-group-limit_irr" label="سقف هر مشتری (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.limit_irr}/>
    <TextField id="credit-group-valid_from" label="اعتبار از (شمسی)" calendar required ltr value={from} onChange={e=>setFrom(e.target.value)} error={fieldErrors.valid_from}/>
    <TextField id="credit-group-valid_to" label="اعتبار تا (شمسی)" calendar ltr value={to} onChange={e=>setTo(e.target.value)} error={fieldErrors.valid_to}/>
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
