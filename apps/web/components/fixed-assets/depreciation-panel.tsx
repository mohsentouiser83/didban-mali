'use client';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { TextField,FormMessage } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { ErrorState,SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { isApiError } from '@/lib/api/client';
import { fixedAssetsApi,type AssetPosition,type DepreciationQuote } from '@/lib/api/fixed-assets';
import { errorMessage } from '@/lib/api/messages';
import { journalDateInput,latinDigits } from '@/lib/journal-format';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { AssetPosting,methodLabels } from './asset-shared';

function QuoteSummary({quote}:{quote:DepreciationQuote}){
  return <div className="grid gap-3"><p className="text-sm text-muted">{formatDate(quote.period_start)} تا {formatDate(quote.period_end)} · {methodLabels[quote.method as keyof typeof methodLabels]??quote.method}</p>
    <dl className="grid gap-3 sm:grid-cols-3">{[['استهلاک این دوره',quote.depreciation_irr],['استهلاک انباشته پیش از دوره',quote.prior_accumulated_irr],['استهلاک انباشته پایان دوره',quote.ending_accumulated_irr],['ارزش دفتری پایان دوره',quote.ending_carrying_irr],['ارزش اسقاط',quote.residual_irr],['کاهش ارزش',quote.impairment_irr]].map(([label,value])=><div key={label} className="rounded-control bg-canvas p-3"><dt className="text-sm text-muted">{label}</dt><dd className="mt-1 font-medium">{formatOrderAmount(value)}</dd></div>)}</dl>
    {quote.earlier_charge_in_period_irr!=='0'&&<p className="text-sm">استهلاک قبلاً ثبت‌شده در دوره {formatOrderAmount(quote.earlier_charge_in_period_irr)}</p>}
  </div>;
}

export function DepreciationPanel({position,onChanged}:{position:AssetPosition;onChanged:()=>void}){
  const {company:{company_id:id},can}=useCompany(),{period}=useCompanyPeriod();
  const assetId=position.asset.id;
  const [selectedYear,setYear]=useState<string|null>(null),[month,setMonth]=useState(Number(latinDigits(journalDateInput()).split('/')[1]));
  const year=selectedYear??String(period?.fiscal_year??latinDigits(journalDateInput()).split('/')[0]);
  const numericYear=Number(latinDigits(year)),valid=/^\d{1,4}$/.test(latinDigits(year))&&numericYear>0;
  const record=useResource(valid&&position.commissioning?`asset-depreciation:${id}:${assetId}:${numericYear}:${month}`:null,async signal=>{try{return await fixedAssetsApi.depreciation(id,assetId,numericYear,month,signal);}catch(error){if(isApiError(error)&&error.status===404)return null;throw error;}});
  const preview=useResource(valid&&position.commissioning&&!position.retired_on&&record.data===null?`asset-depreciation-quote:${id}:${assetId}:${numericYear}:${month}:${position.accumulated_irr}:${position.impairment_irr}`:null,signal=>fixedAssetsApi.preview(id,assetId,numericYear,month,signal));
  const form=useFormSubmit('depreciation-prepare'),toast=useToast();
  const quote=record.data?.quote??preview.data;
  async function prepare(){
    const result=await form.submit(()=>fixedAssetsApi.prepareDepreciation(id,assetId,numericYear,month,record.data?.journal.version??null));
    if(result){record.setData(result);toast.success('پیش‌نویس استهلاک آماده شد.');}
  }
  return <Panel className="grid gap-3"><PanelTitle>استهلاک دوره مالی</PanelTitle>
    {!position.commissioning?<p className="text-sm text-muted">ابتدا بهره‌برداری و مبنای استهلاک را ثبت کنید.</p>:<>
      <div className="grid gap-3 sm:grid-cols-2"><TextField id="asset-depreciation-year" label="سال مالی" ltr value={year} onChange={event=>{setYear(event.target.value);form.clearErrors();}} error={!valid?'سال معتبر وارد کنید.':undefined}/><SelectField id="asset-depreciation-month" label="ماه دوره مالی" value={String(month)} options={Array.from({length:12},(_,i)=>({value:String(i+1),label:toPersianDigits(String(i+1))}))} onChange={event=>{setMonth(Number(event.target.value));form.clearErrors();}}/></div>
      {record.loading||preview.loading?<SkeletonRows/>:record.error?<ErrorState message={errorMessage(record.error)} action={<Button onClick={record.reload}>تلاش مجدد</Button>}/>:preview.error?<ErrorState message={errorMessage(preview.error)} action={<Button onClick={preview.reload}>تلاش مجدد</Button>}/>:quote?<QuoteSummary quote={quote}/>:position.retired_on&&<p className="text-sm text-muted">دارایی خارج شده است. می‌توانید سند دوره‌های ثبت‌شده را مشاهده کنید.</p>}
      {record.data&&<><Badge tone={record.data.journal.status==='posted'?'success':'warning'}>{record.data.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس سند'}</Badge><JournalPostingReview journal={record.data.journal}/><div className="flex flex-wrap gap-2">{record.data.journal.status==='draft'&&!position.retired_on&&can('fixed_assets','create')&&<Button variant="secondary" busy={form.busy} onClick={prepare}>بازآماده‌سازی</Button>}<AssetPosting journal={record.data.journal} onPost={()=>fixedAssetsApi.postDepreciation(id,assetId,numericYear,month,record.data!.journal)} onSaved={()=>{record.reload();onChanged();toast.success('استهلاک ثبت قطعی شد.');}}/></div></>}
      {!record.data&&quote&&!record.loading&&!position.retired_on&&BigInt(quote.depreciation_irr)>0n&&can('fixed_assets','create')&&<Button className="justify-self-start" busy={form.busy} onClick={prepare}>آماده‌سازی پیش‌نویس استهلاک</Button>}
      <FormMessage>{form.formError}</FormMessage>
    </>}
  </Panel>;
}
