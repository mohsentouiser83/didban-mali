'use client';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { TextField,TextAreaField,FormMessage } from '@/components/ui/field';
import { AmountField } from '@/components/ui/amount-field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { accessApi } from '@/lib/api/access';
import { taxApi,type FiscalComparison,type FiscalSubject,type ObservationStatus } from '@/lib/api/tax';
import type { OrderKind } from '@/lib/api/trade-orders';
import { journalDateInput,journalDateToIso,latinDigits } from '@/lib/journal-format';
import { subjectLabels,observationLabels,directionLabels } from './tax-shared';

const rial=(value:string)=>/^\d{1,26}$/.test(value);
export function FiscalObservationDialog({direction,onClose,onSaved}:{direction:OrderKind;onClose:()=>void;onSaved:(row:FiscalComparison)=>void}){
  const {company:{company_id:id},can,access}=useCompany();
  const [branch,setBranch]=useState(access?.branch_scope==='selected'?access.branch_ids[0]??'':''),[fiscalId,setFiscalId]=useState(''),[subject,setSubject]=useState<FiscalSubject>('original'),[reference,setReference]=useState(''),[hash,setHash]=useState(''),[row,setRow]=useState(''),[reportVersion,setReportVersion]=useState(''),[date,setDate]=useState(journalDateInput),[companyCode,setCompanyCode]=useState(''),[partyCode,setPartyCode]=useState(''),[net,setNet]=useState(''),[vat,setVat]=useState('0'),[levies,setLevies]=useState('0'),[gross,setGross]=useState(''),[status,setStatus]=useState<ObservationStatus>('unknown'),[statusReference,setStatusReference]=useState(''),[reason,setReason]=useState('');
  const branches=useResource(can('branches','view')?`tax-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  const branchOptions=(branches.data??[]).filter(value=>access?.branch_scope==='all'||access?.branch_ids.includes(value.id)).map(value=>({value:value.id,label:value.name}));
  if(access?.branch_scope==='all')branchOptions.unshift({value:'',label:'بدون شعبه'});
  const form=useFormSubmit('fiscal-observation');
  async function save(){
    const errors:Record<string,string>={},iso=journalDateToIso(date),numericRow=Number(latinDigits(row));
    if(!/^[A-Z0-9]{22}$/.test(fiscalId))errors.fiscal_id='شناسه مالیاتی ۲۲ کاراکتری معتبر وارد کنید.';
    if(subject!=='original'&&(!/^[A-Z0-9]{22}$/.test(reference)||reference===fiscalId))errors.reference_fiscal_id='شناسه مرجع معتبر و متفاوت وارد کنید.';
    if(!/^[0-9a-f]{64}$/.test(hash))errors.source_sha256='اثر انگشت SHA-256 معتبر وارد کنید.';
    if(!Number.isInteger(numericRow)||numericRow<1||numericRow>2147483647)errors.source_row='شماره ردیف معتبر وارد کنید.';
    if(!reportVersion.trim())errors.report_version='نسخه گزارش منبع الزامی است.';
    if(!iso)errors.document_date='تاریخ معتبر وارد کنید.';
    for(const [key,value] of [['company_economic_code',companyCode],['counterparty_economic_code',partyCode]])if(value&&!/^\d{10,14}$/.test(latinDigits(value)))errors[key]='کد اقتصادی معتبر وارد کنید.';
    for(const [key,value] of [['net_irr',net],['vat_irr',vat],['other_levies_irr',levies],['gross_irr',gross]])if(!rial(value))errors[key]='مبلغ ریالی معتبر وارد کنید.';
    if([net,vat,levies,gross].every(rial)&&BigInt(net)+BigInt(vat)+BigInt(levies)!==BigInt(gross))errors.gross_irr='ناخالص با جمع اقلام برابر نیست.';
    if(subject!=='original'&&!reason.trim())errors.reason='علت صورت‌حساب مرجع‌دار الزامی است.';
    if(access?.branch_scope==='selected'&&!branch)errors.branch_id='شعبه را انتخاب کنید.';
    if(!iso||Object.keys(errors).length){form.reject(errors);return;}
    const result=await form.submit(()=>taxApi.compare(id,{direction,branch_id:branch||null,fiscal_id:fiscalId,subject,reference_fiscal_id:subject==='original'?null:reference,source_sha256:hash,source_row:numericRow,observation:{report_version:reportVersion,document_date:iso,company_economic_code:latinDigits(companyCode)||null,counterparty_economic_code:latinDigits(partyCode)||null,net_irr:net,vat_irr:vat,other_levies_irr:levies,gross_irr:gross,observed_status:status,status_reference:statusReference||null,reason:subject==='original'?null:reason},invoice:null}));if(result)onSaved(result);
  }
  return <Dialog open title={`ثبت مشاهده صورت‌حساب ${directionLabels[direction]}`} size="lg" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} onClick={save}>ثبت مشاهده</Button>}><div className="grid gap-3 sm:grid-cols-2">
    <SelectField id="fiscal-observation-branch_id" label="شعبه" value={branch} options={branchOptions} onChange={event=>setBranch(event.target.value)} error={form.fieldErrors.branch_id}/>
    <TextField id="fiscal-observation-fiscal_id" label="شماره مالیاتی" ltr required value={fiscalId} maxLength={22} onChange={event=>setFiscalId(event.target.value.toUpperCase())} error={form.fieldErrors.fiscal_id}/>
    <SelectField id="fiscal-observation-subject" label="موضوع صورت‌حساب" value={subject} options={Object.entries(subjectLabels).map(([value,label])=>({value,label}))} onChange={event=>setSubject(event.target.value as FiscalSubject)}/>
    {subject!=='original'&&<TextField id="fiscal-observation-reference_fiscal_id" label="شماره مالیاتی مرجع" ltr required maxLength={22} value={reference} onChange={event=>setReference(event.target.value.toUpperCase())} error={form.fieldErrors.reference_fiscal_id}/>}
    <TextField id="fiscal-observation-source_sha256" label="اثر انگشت گزارش منبع (SHA-256)" ltr required maxLength={64} value={hash} onChange={event=>setHash(event.target.value.toLowerCase())} error={form.fieldErrors.source_sha256}/>
    <TextField id="fiscal-observation-source_row" label="شماره ردیف گزارش" ltr required inputMode="numeric" value={row} onChange={event=>setRow(event.target.value)} error={form.fieldErrors.source_row}/>
    <TextField id="fiscal-observation-report_version" label="نسخه گزارش منبع" required maxLength={160} value={reportVersion} onChange={event=>setReportVersion(event.target.value)} error={form.fieldErrors.report_version}/>
    <TextField id="fiscal-observation-document_date" label="تاریخ صورت‌حساب (شمسی)" calendar ltr required value={date} onChange={event=>setDate(event.target.value)} error={form.fieldErrors.document_date}/>
    <TextField id="fiscal-observation-company_economic_code" label="کد اقتصادی شرکت" ltr maxLength={14} value={companyCode} onChange={event=>setCompanyCode(event.target.value)} error={form.fieldErrors.company_economic_code}/>
    <TextField id="fiscal-observation-counterparty_economic_code" label="کد اقتصادی طرف حساب" ltr maxLength={14} value={partyCode} onChange={event=>setPartyCode(event.target.value)} error={form.fieldErrors.counterparty_economic_code}/>
    <AmountField id="fiscal-observation-net_irr" label="خالص (ریال)" required value={net} onValueChange={setNet} error={form.fieldErrors.net_irr}/>
    <AmountField id="fiscal-observation-vat_irr" label="ارزش افزوده (ریال)" required value={vat} onValueChange={setVat} error={form.fieldErrors.vat_irr}/>
    <AmountField id="fiscal-observation-other_levies_irr" label="سایر عوارض (ریال)" required value={levies} onValueChange={setLevies} error={form.fieldErrors.other_levies_irr}/>
    <AmountField id="fiscal-observation-gross_irr" label="ناخالص گزارش‌شده (ریال)" required value={gross} onValueChange={setGross} error={form.fieldErrors.gross_irr}/>
    <SelectField id="fiscal-observation-observed_status" label="وضعیت مشاهده‌شده" value={status} options={Object.entries(observationLabels).map(([value,label])=>({value,label}))} onChange={event=>setStatus(event.target.value as ObservationStatus)}/>
    <TextField id="fiscal-observation-status_reference" label="مرجع نتیجه یا استعلام" value={statusReference} maxLength={160} onChange={event=>setStatusReference(event.target.value)} error={form.fieldErrors.status_reference}/>
    {subject!=='original'&&<div className="sm:col-span-2"><TextAreaField id="fiscal-observation-reason" label="علت اصلاح، ابطال یا برگشت" required value={reason} maxLength={500} onChange={event=>setReason(event.target.value)} error={form.fieldErrors.reason}/></div>}<div className="sm:col-span-2"><FormMessage>{form.formError}</FormMessage></div>
  </div></Dialog>;
}
