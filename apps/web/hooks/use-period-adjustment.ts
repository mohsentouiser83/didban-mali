'use client';
import { useState } from 'react';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import type { FieldErrors } from '@/hooks/use-form-submit';
import { journalsApi,type PeriodAdjustmentInput,type PeriodAdjustmentKind,type PeriodAdjustment } from '@/lib/api/journals';
import { chartApi } from '@/lib/api/chart';
import { journalDateInput,journalDateToIso } from '@/lib/journal-format';

export function usePeriodAdjustment(enabled:boolean,initial:PeriodAdjustment|null|undefined,branch:string,kindForCreate?:PeriodAdjustmentKind){
  const {company:{company_id:id},can}=useCompany();
  const kind:PeriodAdjustmentKind=initial?.kind??kindForCreate??'expense_accrual';
  const [reference,setReference]=useState(initial?.source_reference??''),[basis,setBasis]=useState(initial?.basis??''),[reason,setReason]=useState(initial?.reason??'');
  const [from,setFrom]=useState(initial?journalDateInput(initial.covered_from):journalDateInput()),[through,setThrough]=useState(initial?journalDateInput(initial.covered_through):journalDateInput());
  const [source,setSource]=useState(initial?.source_journal_id??''),[position,setPosition]=useState(initial?.source_position?String(initial.source_position):'');
  const [search,setSearch]=useState(''),[query,setQuery]=useState('');
  const sources=useResource(enabled?`adjustment-sources:${id}:${query}`:null,signal=>journalsApi.list(id,{status:'posted',search:query,limit:100,offset:0},signal));
  const selected=useResource(enabled&&source?`adjustment-source:${id}:${source}`:null,signal=>journalsApi.get(id,source,signal));
  const roles=useResource(enabled&&kind==='prepayment_recognition'&&can('chart_of_accounts','view')?`chart-roles:${id}`:null,signal=>chartApi.roles(id,{signal}));
  const prepaidRole=roles.data?.find(row=>row.role==='prepaid_expense')?.account_id;
  const eligible=(sources.data??[]).filter(row=>row.branch_id===(branch||null)&&!row.reversal_id&&!row.reverses_id&&
    (kind!=='prepayment_recognition'||!prepaidRole||row.lines.some(line=>line.side==='debit'&&line.account_id===prepaidRole)));
  const sourceOptions=selected.data&&!eligible.some(row=>row.id===source)?[selected.data,...eligible]:eligible;
  const debitLines=selected.data?.lines.filter(line=>line.side==='debit'&&(!prepaidRole||line.account_id===prepaidRole))??[];

  function chooseSource(value:string){setSource(value);setPosition('');}
  function validate(documentDate:string):{value:PeriodAdjustmentInput|null;errors:FieldErrors}{
    const start=journalDateToIso(from),end=journalDateToIso(through),errors:FieldErrors={};
    if(!reference.trim())errors.source_reference='مرجع مدرک را وارد کنید.';
    if(!basis.trim())errors.basis='مبنای محاسبه را وارد کنید.';
    if(!reason.trim())errors.reason='علت تعدیل را وارد کنید.';
    if(!start)errors.covered_from='تاریخ معتبر وارد کنید.';
    if(!end||!start||end<start||end>documentDate)errors.covered_through='تاریخ پایان باید پس از شروع و حداکثر تاریخ سند باشد.';
    if(source&&(!selected.data||selected.data.status!=='posted'||selected.data.branch_id!==(branch||null)||selected.data.document_date>documentDate||selected.data.reversal_id))errors.source_journal_id='سند قطعی معتبر در همین شعبه انتخاب کنید.';
    if(kind==='prepayment_recognition'){
      if(!source)errors.source_journal_id='سند پیش‌پرداخت را انتخاب کنید.';
      if(!position||!debitLines.some(line=>String(line.position)===position))errors.source_position='آرتیکل بدهکار پیش‌پرداخت را انتخاب کنید.';
      if(start&&selected.data&&start<selected.data.document_date)errors.covered_from='پوشش تعدیل باید پس از تاریخ سند پیش‌پرداخت باشد.';
    }
    if(!start||!end||Object.keys(errors).length)return {value:null,errors};
    return {value:{kind,source_reference:reference.trim(),basis:basis.trim(),reason:reason.trim(),covered_from:start,covered_through:end,source_journal_id:source||null,source_version:source?selected.data!.version:null,source_position:kind==='prepayment_recognition'?Number(position):null},errors};
  }
  return {kind,reference,setReference,basis,setBasis,reason,setReason,from,setFrom,through,setThrough,source,chooseSource,position,setPosition,search,setSearch,searchSources:()=>setQuery(search.trim()),sources,selected,sourceOptions,debitLines,validate};
}
export type AdjustmentEditor=ReturnType<typeof usePeriodAdjustment>;
