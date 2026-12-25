'use client';
import { useState } from 'react';
import { Button,ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { AmountField } from '@/components/ui/amount-field';
import { FormMessage,TextField,TextAreaField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { ErrorState,SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { chartApi } from '@/lib/api/chart';
import { journalsApi } from '@/lib/api/journals';
import { fixedAssetsApi,type Asset,type AssetCategory,type AssetInput,type CategoryInput } from '@/lib/api/fixed-assets';
import { journalDateInput,journalDateToIso,latinDigits } from '@/lib/journal-format';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { accountOptions,basisLabels,validRial,validLife,depreciationLabels,depreciationFormulas } from './asset-shared';

export function CategoryDialog({onClose,onSaved}:{onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const accounts=useResource(`asset-chart:${id}`,signal=>chartApi.accounts(id,{signal}));
  const [values,setValues]=useState<CategoryInput>({life_days:null,depreciation_method:null,code:'',name:'',cost_account_id:'',accumulated_account_id:null,expense_account_id:null});
  const [days,setDays]=useState('');
  const form=useFormSubmit('asset-category');
  const depreciable=Boolean(days||values.depreciation_method||values.accumulated_account_id||values.expense_account_id);
  function set<K extends keyof CategoryInput>(key:K,value:CategoryInput[K]){setValues(old=>({...old,[key]:value}));}
  async function save(){
    const errors:Record<string,string>={};
    for(const key of ['code','name'] as const)if(!values[key].trim())errors[key]='این فیلد الزامی است.';
    const life=latinDigits(days);
    if(depreciable){
      if(!validLife(life))errors.life_days='عمر مفید را به روز و به صورت عدد صحیح مثبت وارد کنید.';
      if(!values.depreciation_method)errors.depreciation_method='روش استهلاک را انتخاب کنید.';
      if(!values.accumulated_account_id)errors.accumulated_account_id='حساب استهلاک انباشته را انتخاب کنید.';
      if(!values.expense_account_id)errors.expense_account_id='حساب هزینه استهلاک را انتخاب کنید.';
    }
    if(!values.cost_account_id)errors.cost_account_id='انتخاب حساب بهای تمام‌شده الزامی است.';
    if(!!values.accumulated_account_id!==!!values.expense_account_id)errors.expense_account_id='هر دو حساب استهلاک لازم است.';
    if(Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>fixedAssetsApi.createCategory(id,{...values,life_days:days?Number(life):null}));if(result)onSaved();
  }
  return <Dialog open title="ثبت گروه دارایی ثابت" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} disabled={!accounts.data} onClick={save}>ثبت گروه</Button>}><div className="grid gap-3">
    <TextField id="asset-category-code" label="کد گروه" ltr required value={values.code} onChange={event=>set('code',event.target.value)} maxLength={40} error={form.fieldErrors.code}/>
    <TextField id="asset-category-name" label="نام گروه" required value={values.name} onChange={event=>set('name',event.target.value)} maxLength={200} error={form.fieldErrors.name}/>
    <TextField id="asset-category-life_days" label="عمر مفید (روز)" required={depreciable} inputMode="numeric"
      value={days} onChange={event=>setDays(event.target.value)} error={form.fieldErrors.life_days}/>
    <SelectField id="asset-category-depreciation_method" label="روش محاسبه استهلاک"
      required={Boolean(days||values.accumulated_account_id||values.expense_account_id)} placeholder="انتخاب روش" value={values.depreciation_method??''}
      options={Object.entries(depreciationLabels).map(([value,label])=>({value,label}))}
      onChange={event=>set('depreciation_method', (event.target.value || null) as CategoryInput['depreciation_method'])}
      error={form.fieldErrors.depreciation_method}
      hint={values.depreciation_method ? depreciationFormulas[values.depreciation_method] : undefined}/>
    {accounts.loading?<SkeletonRows/>:accounts.error?<ErrorState message={errorMessage(accounts.error)} action={<Button onClick={accounts.reload}>تلاش مجدد</Button>}/>:<>
    <SelectField id="asset-category-cost_account_id" label="حساب بهای تمام‌شده دارایی" required value={values.cost_account_id} placeholder="انتخاب حساب معین" options={accountOptions(accounts.data??[],'debit',['2'])} onChange={event=>set('cost_account_id',event.target.value)} error={form.fieldErrors.cost_account_id}/>
    <SelectField id="asset-category-accumulated_account_id" label="حساب استهلاک انباشته" value={values.accumulated_account_id??''} options={[{value:'',label:'بدون حساب استهلاک'},...accountOptions(accounts.data??[],'credit',['2'],true)]} onChange={event=>set('accumulated_account_id',event.target.value||null)} error={form.fieldErrors.accumulated_account_id}/>
    <SelectField id="asset-category-expense_account_id" label="حساب هزینه استهلاک" value={values.expense_account_id??''} options={[{value:'',label:'بدون حساب هزینه'},...accountOptions(accounts.data??[],'debit',['7','8'],true)]} onChange={event=>set('expense_account_id',event.target.value||null)} error={form.fieldErrors.expense_account_id}/></>}
    <FormMessage>{form.formError}</FormMessage></div></Dialog>;
}

export function AssetRegisterDialog({basis,categories,assets,onClose,onSaved}:{basis:AssetInput["basis"];categories:AssetCategory[];assets:Asset[];onClose:()=>void;onSaved:(row:Asset)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [category,setCategory]=useState(''),[search,setSearch]=useState(''),[submittedSearch,setSubmittedSearch]=useState(''),[source,setSource]=useState(''),[line,setLine]=useState(''),[openingLine,setOpeningLine]=useState('');
  const [code,setCode]=useState(''),[name,setName]=useState(''),[serial,setSerial]=useState(''),[location,setLocation]=useState(''),[custodian,setCustodian]=useState(''),[parent,setParent]=useState(''),[date,setDate]=useState(journalDateInput),[amount,setAmount]=useState(''),[accumulated,setAccumulated]=useState('0'),[evidence,setEvidence]=useState('');
  const selectedCategory=categories.find(row=>row.id===category);
  const journals=useResource(`asset-journal-search:${id}:${submittedSearch}`,signal=>journalsApi.list(id,{status:'posted',search:submittedSearch,offset:0,limit:100},signal));
  const detail=useResource(source?`asset-source:${id}:${source}`:null,signal=>journalsApi.get(id,source,signal));
  const sourceRows=(journals.data??[]).filter(row=>!row.reversal_id&&!row.reverses_id&&(basis==='opening'?row.kind==='opening':row.kind!=='opening')&&(!selectedCategory||row.lines.some(line=>line.account_id===selectedCategory.cost_account_id&&line.side==='debit')));
  const costLines=detail.data?.lines.filter(row=>row.account_id===selectedCategory?.cost_account_id&&row.side==='debit')??[];
  const accumulatedLines=detail.data?.lines.filter(row=>row.account_id===selectedCategory?.accumulated_account_id&&row.side==='credit')??[];
  const form=useFormSubmit('asset-register');
  function clearSource(){setSource('');setLine('');setOpeningLine('');setAmount('');setAccumulated('0');setParent('');}
  async function save(){
    const errors:Record<string,string>={},iso=basis==='acquired'?detail.data?.document_date:journalDateToIso(date);
    if(!code.trim())errors.code='کد الزامی است.';if(!name.trim())errors.name='نام الزامی است.';if(!category)errors.category_id='گروه را انتخاب کنید.';if(!location.trim())errors.location='محل استقرار الزامی است.';
    if(!detail.data||!source)errors.source_journal_id='سند قطعی را انتخاب کنید.';if(!line)errors.cost_position='ردیف دارایی را انتخاب کنید.';if(!iso)errors.acquired_on='تاریخ معتبر وارد کنید.';
    if(!validRial(amount)||BigInt(amount)<=0n)errors.cost_irr='مبلغ مثبت ریالی وارد کنید.';if(!validRial(accumulated))errors.opening_accumulated_irr='مبلغ معتبر وارد کنید.';else if(BigInt(accumulated)>0n&&!openingLine)errors.accumulated_position='ردیف استهلاک انباشته را انتخاب کنید.';
    if(!evidence.trim())errors.evidence='مدرک الزامی است.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>fixedAssetsApi.register(id,{code,name,category_id:category,parent_asset_id:parent||null,serial_number:serial||null,location,custodian:custodian||null,acquired_on:iso,basis,source_journal_id:source,cost_position:Number(line),cost_irr:amount,accumulated_position:basis==='opening'&&BigInt(accumulated)>0n?Number(openingLine):null,opening_accumulated_irr:basis==='opening'?accumulated:'0',evidence}));if(result)onSaved(result);
  }
  return <Dialog open title={`ثبت دارایی ثابت · ${basisLabels[basis]}`} size="lg" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ثبت دارایی</Button>}><div className="grid gap-3 sm:grid-cols-2">
    <TextField id="asset-register-code" label="کد دارایی" required ltr value={code} onChange={event=>setCode(event.target.value)} maxLength={40} error={form.fieldErrors.code}/>
    <TextField id="asset-register-name" label="نام دارایی" required value={name} onChange={event=>setName(event.target.value)} maxLength={200} error={form.fieldErrors.name}/>
    <SelectField id="asset-register-category_id" label="گروه دارایی" required placeholder="انتخاب گروه" value={category} options={categories.map(row=>({value:row.id,label:`${row.code} · ${row.name}`}))} onChange={event=>{setCategory(event.target.value);setLine('');setOpeningLine('');setAmount('');setAccumulated('0');}} error={form.fieldErrors.category_id}/>

    <div className="sm:col-span-2 grid gap-2"><div className="flex items-end gap-2"><div className="flex-1"><TextField id="asset-source-search" label="جست‌وجوی سند قطعی" value={search} onChange={event=>setSearch(event.target.value)}/></div><Button variant="secondary" onClick={()=>setSubmittedSearch(search.trim())}>جست‌وجو</Button></div>
    {journals.error?<ErrorState message={errorMessage(journals.error)} action={<Button onClick={journals.reload}>تلاش مجدد</Button>}/>:<SelectField id="asset-register-source_journal_id" label="سند مبنا" required value={source} placeholder={journals.loading?'در حال بارگذاری':'انتخاب سند'} options={sourceRows.map(row=>({value:row.id,label:`${row.number??row.provisional_number} · ${formatDate(row.document_date)} · ${row.description}`}))} onChange={event=>{clearSource();setSource(event.target.value);}} error={form.fieldErrors.source_journal_id}/>}
    {detail.error?<ErrorState message={errorMessage(detail.error)} action={<Button onClick={detail.reload}>تلاش مجدد</Button>}/>:detail.data&&<><p className="text-sm text-muted">نسخه {toPersianDigits(String(detail.data.version))} · {formatDate(detail.data.document_date)}</p><ButtonLink className="justify-self-start" variant="ghost" href={`/companies/${id}/journals/${detail.data.id}`}>مشاهدهٔ سند مبنا</ButtonLink></>}
    </div>
    <SelectField id="asset-register-cost_position" label="ردیف بدهکار دارایی" required placeholder="انتخاب ردیف" value={line} options={costLines.map(row=>({value:String(row.position),label:`${row.account_code} · ${formatOrderAmount(row.amount_irr)}`}))} onChange={event=>{setLine(event.target.value);setAmount(costLines.find(row=>String(row.position)===event.target.value)?.amount_irr??'');}} error={form.fieldErrors.cost_position}/>
    <AmountField id="asset-register-cost_irr" label="بهای دارایی (ریال)" required value={amount} onValueChange={setAmount} error={form.fieldErrors.cost_irr}/>
    {basis==='opening'&&<><TextField id="asset-register-acquired_on" label="تاریخ تحصیل (شمسی)" calendar ltr required value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.acquired_on}/><SelectField id="asset-register-accumulated_position" label="ردیف افتتاحیه استهلاک انباشته" value={openingLine} options={[{value:'',label:'بدون استهلاک افتتاحیه'},...accumulatedLines.map(row=>({value:String(row.position),label:`${row.account_code} · ${formatOrderAmount(row.amount_irr)}`}))]} onChange={event=>{setOpeningLine(event.target.value);setAccumulated(accumulatedLines.find(row=>String(row.position)===event.target.value)?.amount_irr??'0');}} error={form.fieldErrors.accumulated_position}/><AmountField id="asset-register-opening_accumulated_irr" label="استهلاک افتتاحیه (ریال)" value={accumulated} onValueChange={setAccumulated} error={form.fieldErrors.opening_accumulated_irr}/></>}
    <SelectField id="asset-register-parent_asset_id" label="دارایی اصلی (برای جزء یا بهبود)" value={parent} options={[{value:'',label:'دارایی مستقل'},...assets.filter(row=>row.branch_id===detail.data?.branch_id).map(row=>({value:row.id,label:`${row.code} · ${row.name}`}))]} onChange={event=>setParent(event.target.value)} error={form.fieldErrors.parent_asset_id}/>
    <TextField id="asset-register-serial_number" label="شماره سریال" value={serial} ltr maxLength={120} onChange={event=>setSerial(event.target.value)} error={form.fieldErrors.serial_number}/>
    <TextField id="asset-register-location" label="محل استقرار" required value={location} onChange={event=>setLocation(event.target.value)} maxLength={200} error={form.fieldErrors.location}/>
    <TextField id="asset-register-custodian" label="مسئول نگهداری" value={custodian} onChange={event=>setCustodian(event.target.value)} maxLength={200} error={form.fieldErrors.custodian}/>
    <div className="sm:col-span-2"><TextAreaField id="asset-register-evidence" label="مدرک ثبت دارایی" required value={evidence} maxLength={240} onChange={event=>setEvidence(event.target.value)} error={form.fieldErrors.evidence}/><FormMessage>{form.formError}</FormMessage></div>
  </div></Dialog>;
}
