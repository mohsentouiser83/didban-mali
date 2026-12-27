'use client';
import { ChoiceField } from '@/components/ui/choice-field';
import { useState,useRef } from 'react';
import { Button } from '@/components/ui/button';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { errorMessage } from '@/lib/api/messages';
import { Dialog } from '@/components/ui/dialog';
import { AmountField } from '@/components/ui/amount-field';
import { FormMessage,TextField,TextAreaField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { chartApi } from '@/lib/api/chart';
import { masterApi } from '@/lib/api/master-data';
import { fixedAssetsApi,type AssetCategory,type AssetPosition,type CommissionInput,type Retirement,type Impairment } from '@/lib/api/fixed-assets';
import { journalDateInput,journalDateToIso,latinDigits } from '@/lib/journal-format';
import { toPersianDigits } from '@/lib/format';
import { accountOptions,methodLabels,validRial,validLife } from './asset-shared';

export function CommissionDialog({category,position,onClose,onSaved}:{category?:AssetCategory;position:AssetPosition;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [date,setDate]=useState(()=>journalDateInput(position.asset.acquired_on)),[method,setMethod]=useState<CommissionInput['method']>(category?.depreciation_method??'straight_line'),[days,setDays]=useState(category?.life_days?toPersianDigits(String(category.life_days)):''),[units,setUnits]=useState(''),[residual,setResidual]=useState('0'),[evidence,setEvidence]=useState('');
  const form=useFormSubmit('commission');
  async function save(){
    const iso=journalDateToIso(date),life=Number(latinDigits(days)),errors:Record<string,string>={};
    if(!iso)errors.in_service_on='تاریخ معتبر وارد کنید.';if(method!=='nondepreciable'&&!validLife(latinDigits(days)))errors.life_days='عمر مفید معتبر به روز وارد کنید.';if(!validRial(residual))errors.residual_irr='مبلغ معتبر وارد کنید.';if(!evidence.trim())errors.evidence='مدرک الزامی است.';
    if(method==='units_of_production' && (!validRial(latinDigits(units)) || BigInt(latinDigits(units))===0n))
      errors.expected_units='کل تولید مورد انتظار را به صورت عدد صحیح مثبت وارد کنید.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>fixedAssetsApi.commission(id,position.asset.id,{in_service_on:iso,method,life_days:method==='nondepreciable'?null:life,expected_units:method==='units_of_production'?latinDigits(units):null,residual_irr:residual,evidence}));if(result)onSaved();
  }
  return <Dialog open title="ثبت بهره‌برداری دارایی" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ثبت بهره‌برداری</Button>}><div className="grid gap-3">
    <TextField id="commission-in_service_on" label="تاریخ شروع بهره‌برداری (شمسی)" calendar ltr required value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.in_service_on}/>
    <SelectField id="commission-method" label="روش استهلاک" value={method} options={Object.entries(methodLabels).map(([value,label])=>({value,label}))} onChange={event=>{const value=event.target.value as CommissionInput['method'];setMethod(value);if(value==='nondepreciable')setResidual(position.carrying_irr);}} error={form.fieldErrors.method}/>
    {method!=='nondepreciable'&&<TextField id="commission-life_days" label="عمر مفید (روز)" required inputMode="numeric" value={days} onChange={event=>setDays(event.target.value)} error={form.fieldErrors.life_days}/>}
    {method==='units_of_production'&&<TextField id="commission-expected_units" label="کل تولید مورد انتظار طی عمر مفید"
      required inputMode="numeric" value={units} onChange={event=>setUnits(event.target.value)} error={form.fieldErrors.expected_units}/>}
    <AmountField id="commission-residual_irr" label="ارزش اسقاط (ریال)" required value={residual} onValueChange={setResidual} error={form.fieldErrors.residual_irr}/>
    <TextAreaField id="commission-evidence" label="مدرک بهره‌برداری و مبنای برآورد" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage>
  </div></Dialog>;
}

export function CustodyDialog({position,onClose,onSaved}:{position:AssetPosition;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [date,setDate]=useState(journalDateInput),[location,setLocation]=useState(position.custody.location),[custodian,setCustodian]=useState(position.custody.custodian??''),[evidence,setEvidence]=useState('');
  const form=useFormSubmit('asset-custody');
  async function save(){
    const iso=journalDateToIso(date),errors:Record<string,string>={};
    if(!iso)errors.moved_on='تاریخ معتبر وارد کنید.';if(!location.trim())errors.location='محل استقرار الزامی است.';if(!evidence.trim())errors.evidence='مدرک الزامی است.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>fixedAssetsApi.move(id,position.asset.id,{version:position.custody.version,moved_on:iso,location,custodian:custodian||null,evidence}));if(result)onSaved();
  }
  return <Dialog open title="انتقال محل استقرار و تحویل دارایی" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ثبت انتقال</Button>}><div className="grid gap-3">
    <TextField id="asset-custody-moved_on" label="تاریخ انتقال (شمسی)" calendar ltr required value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.moved_on}/>
    <TextField id="asset-custody-location" label="محل استقرار جدید" required value={location} onChange={event=>setLocation(event.target.value)} maxLength={200} error={form.fieldErrors.location}/>
    <TextField id="asset-custody-custodian" label="مسئول نگهداری جدید" value={custodian} onChange={event=>setCustodian(event.target.value)} maxLength={200} error={form.fieldErrors.custodian}/>
    <TextAreaField id="asset-custody-evidence" label="مدرک تحویل و انتقال" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage></div></Dialog>;
}

export function RetirementDialog({mode,position,previous,onClose,onSaved}:{mode:"sale"|"disposal";position?:AssetPosition;previous?:Retirement;onClose:()=>void;onSaved:(assetId:string)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const available = useResource(position ? null : `available-assets:${id}`, signal => fixedAssetsApi.sales(id, signal, true));
  const [assetId, setAssetId] = useState(position?.asset.id ?? '');
  const asset = position?.asset ?? available.data?.find(row => row.asset_id === assetId);
  const [date,setDate]=useState(previous?journalDateInput(previous.retired_on):journalDateInput()),[reason,setReason]=useState(previous?.reason??''),[evidence,setEvidence]=useState(previous?.evidence??''),[proceeds,setProceeds]=useState(mode==='sale'&&previous?.proceeds_irr!=='0'?previous?.proceeds_irr??'':'0'),[kind,setKind]=useState<'bank_account'|'cash_box'>(previous?.instrument_kind??'bank_account'),[instrument,setInstrument]=useState(previous?.instrument_id??'');
  const hasProceeds=validRial(proceeds)&&BigInt(proceeds)>0n;
  const instruments=useResource(hasProceeds&&can(kind==='bank_account'?'bank_accounts':'cashboxes','view')?`asset-retirement-instruments:${id}:${kind}`:null,signal=>masterApi.list(id,kind,signal));
  const form=useFormSubmit('retirement');
  async function save(){
    const iso=journalDateToIso(date),errors:Record<string,string>={};
    if (!asset) errors.asset_id = 'دارایی را انتخاب کنید.';
    if(!iso)errors.retired_on='تاریخ معتبر وارد کنید.';if(!reason.trim())errors.reason='علت الزامی است.';if(!evidence.trim())errors.evidence='مدرک الزامی است.';if(!validRial(proceeds)||(mode==='sale'&&!hasProceeds))errors.proceeds_irr='مبلغ مثبت و معتبر وارد کنید.';if(hasProceeds&&!instrument)errors.instrument_id='حساب دریافت را انتخاب کنید.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>fixedAssetsApi.prepareRetirement(id,assetId,{version:previous?.journal.version??null,retired_on:iso,reason,evidence,proceeds_irr:proceeds,instrument_kind:hasProceeds?kind:null,instrument_id:hasProceeds?instrument:null}));if(result)onSaved(assetId);
  }
  const unavailable = !position && !available.data?.length;
  return <Dialog open title={mode==="sale"?"آماده‌سازی فروش دارایی":"آماده‌سازی خروج بدون دریافت"} onClose={()=>{if(!form.busy)onClose();}} footer={!unavailable && <Button busy={form.busy} onClick={save}>آماده‌سازی پیش‌نویس</Button>}><div className="grid gap-3">
    {unavailable ? available.loading ? <SkeletonRows /> : available.error ?
      <ErrorState message={errorMessage(available.error)} action={<Button onClick={available.reload}>تلاش مجدد</Button>} /> :
      <EmptyState title="دارایی آمادهٔ فروش در دسترس نیست." /> : <>
    {!position && <SelectField id="retirement-asset_id" label="دارایی" required value={assetId}
      placeholder="انتخاب دارایی" disabled={form.busy} error={form.fieldErrors.asset_id}
      options={(available.data ?? []).map(row => ({ value: row.asset_id, label: row.name + ' · ' + row.code }))}
      onChange={event => { setAssetId(event.target.value); setInstrument(''); form.clearFieldErrors(['asset_id', 'instrument_id']); }} />}
    <TextField id="retirement-retired_on" label="تاریخ خروج (شمسی)" calendar ltr required value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.retired_on}/>
    {mode==="sale"&&<AmountField id="retirement-proceeds_irr" label="وجه دریافتی فروش (ریال)" required value={proceeds} onValueChange={setProceeds} error={form.fieldErrors.proceeds_irr}/>}
    {hasProceeds&&<><ChoiceField label="نوع دریافت" value={kind} options={[{value:"bank_account",label:"بانک"},{value:"cash_box",label:"صندوق"}]} onChange={value=>{setKind(value);setInstrument("");}}/><SelectField id="retirement-instrument_id" label="حساب دریافت" required value={instrument} placeholder="انتخاب حساب" options={(instruments.data??[]).filter(row=>row.is_active&&row.currency_code==='IRR'&&(row.branch_id===asset?.branch_id||!row.branch_id)).map(row=>({value:row.id,label:row.name}))} onChange={event=>setInstrument(event.target.value)} error={form.fieldErrors.instrument_id}/></>}
    <TextAreaField id="retirement-reason" label="علت خروج" required value={reason} onChange={event=>setReason(event.target.value)} maxLength={240} error={form.fieldErrors.reason}/><TextAreaField id="retirement-evidence" label="مدرک خروج یا فروش" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage></>}</div></Dialog>;
}

export function ImpairmentDialog({position,onClose,onSaved}:{position:AssetPosition;onClose:()=>void;onSaved:(row:Impairment)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [date,setDate]=useState(journalDateInput),[recoverable,setRecoverable]=useState(''),[residual,setResidual]=useState(position.commissioning?.residual_irr??'0'),[contra,setContra]=useState(''),[result,setResult]=useState(''),[reason,setReason]=useState(''),[evidence,setEvidence]=useState('');
  const accounts=useResource(`asset-chart:${id}`,signal=>chartApi.accounts(id,{signal}));
  const categories=useResource(`asset-categories:${id}`,signal=>fixedAssetsApi.categories(id,signal));
  const reservedAccounts=new Set((categories.data??[]).flatMap(row=>[row.cost_account_id,row.accumulated_account_id]));
  const form=useFormSubmit('impairment'),key=useRef<string|null>(null);
  async function save(){
    const iso=journalDateToIso(date),errors:Record<string,string>={};
    if(!iso)errors.effective_on='تاریخ معتبر وارد کنید.';if(!validRial(recoverable))errors.recoverable_irr='مبلغ معتبر وارد کنید.';if(!validRial(residual))errors.residual_irr='مبلغ معتبر وارد کنید.';if(!contra)errors.contra_account_id='حساب را انتخاب کنید.';if(!result)errors.result_account_id='حساب را انتخاب کنید.';if(!reason.trim())errors.reason='علت الزامی است.';if(!evidence.trim())errors.evidence='مدرک الزامی است.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const row=await form.submit(()=>fixedAssetsApi.prepareImpairment(id,position.asset.id,{effective_on:iso,recoverable_irr:recoverable,residual_irr:residual,contra_account_id:contra,result_account_id:result,reason,evidence},key.current??=crypto.randomUUID()));if(row)onSaved(row);
  }
  return <Dialog open title="ارزیابی کاهش ارزش دارایی" size="lg" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>آماده‌سازی پیش‌نویس</Button>}><div className="grid gap-3 sm:grid-cols-2">
    <TextField id="impairment-effective_on" label="تاریخ ارزیابی (شمسی)" calendar required ltr value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.effective_on}/>
    <AmountField id="impairment-recoverable_irr" label="مبلغ بازیافتنی (ریال)" required value={recoverable} onValueChange={setRecoverable} error={form.fieldErrors.recoverable_irr}/>
    <AmountField id="impairment-residual_irr" label="ارزش اسقاط تجدیدنظر‌شده (ریال)" required value={residual} onValueChange={setResidual} error={form.fieldErrors.residual_irr}/>
    <SelectField id="impairment-contra_account_id" label="حساب کاهنده ارزش دارایی" placeholder="انتخاب حساب" value={contra} options={accountOptions(accounts.data??[],'credit',['2'],true).filter(row=>!reservedAccounts.has(row.value))} onChange={event=>setContra(event.target.value)} error={form.fieldErrors.contra_account_id}/>
    <SelectField id="impairment-result_account_id" label="حساب زیان یا برگشت کاهش ارزش" placeholder="انتخاب حساب" value={result} options={accountOptions(accounts.data??[],'debit',['7','8'],true)} onChange={event=>setResult(event.target.value)} error={form.fieldErrors.result_account_id}/>
    <div className="sm:col-span-2 grid gap-3"><TextAreaField id="impairment-reason" label="علت ارزیابی" required value={reason} onChange={event=>setReason(event.target.value)} maxLength={240} error={form.fieldErrors.reason}/><TextAreaField id="impairment-evidence" label="مدرک مبلغ بازیافتنی" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage></div>
  </div></Dialog>;
}
