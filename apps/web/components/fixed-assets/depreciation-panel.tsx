'use client';
import { DetailFields, DetailActions, detailIcon } from '@/components/ui/detail';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { ErrorState,SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { isApiError } from '@/lib/api/client';
import { fixedAssetsApi,type AssetPosition,type DepreciationQuote,type Production } from '@/lib/api/fixed-assets';
import { errorMessage } from '@/lib/api/messages';
import { journalDateInput,latinDigits } from '@/lib/journal-format';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { AssetPosting,methodLabels,validRial } from './asset-shared';

function QuoteSummary({quote}:{quote:DepreciationQuote}){
  return <div className="grid gap-3"><p className="text-sm text-muted">{formatDate(quote.period_start)} تا {formatDate(quote.period_end)} · {methodLabels[quote.method as keyof typeof methodLabels]??quote.method}</p>
    <DetailFields fields={[
      ['استهلاک این دوره', formatOrderAmount(quote.depreciation_irr), 'amount'],
      ['استهلاک انباشته پیش از دوره', formatOrderAmount(quote.prior_accumulated_irr), 'amount'],
      ['استهلاک انباشته پایان دوره', formatOrderAmount(quote.ending_accumulated_irr), 'amount'],
      ['ارزش دفتری پایان دوره', formatOrderAmount(quote.ending_carrying_irr), 'balance'],
      ['ارزش اسقاط', formatOrderAmount(quote.residual_irr), 'amount'],
      ['کاهش ارزش', formatOrderAmount(quote.impairment_irr), 'difference']
    ]} />
    {quote.period_units!==null&&<p className="text-sm">
      تولید دوره {toPersianDigits(quote.period_units)} از {toPersianDigits(quote.expected_units??'')} ·
      مدرک {quote.production_evidence} · نسخه {toPersianDigits(String(quote.production_version))}
    </p>}
    {quote.earlier_charge_in_period_irr!=='0'&&<p className="text-sm">استهلاک قبلاً ثبت‌شده در دوره {formatOrderAmount(quote.earlier_charge_in_period_irr)}</p>}
  </div>;
}

export function DepreciationPanel(props:{position:AssetPosition;onChanged:()=>void}){
  const {year}=useCompanyPeriod();
  return <DepreciationPeriod key={year ?? "unselected"} {...props}/>;
}

function ProductionForm({item,onSave}:{item:Production|null;onSave:(body:Production)=>Promise<void>}){
  const [units,setUnits]=useState(toPersianDigits(item?.units??''));
  const [evidence,setEvidence]=useState(item?.evidence??'');
  const form=useFormSubmit('asset-production');
  async function save(){
    const errors:Record<string,string>={};
    if(!validRial(latinDigits(units)))errors.units='تعداد تولید را به صورت عدد صحیح نامنفی وارد کنید.';
    if(!evidence.trim())errors.evidence='مدرک تولید را وارد کنید.';
    if(Object.keys(errors).length){form.reject(errors);return;}
    await form.submit(()=>onSave({version:item?.version??0,units:latinDigits(units),evidence}));
  }
  return <div className="grid gap-3 sm:grid-cols-2">
    <TextField id="asset-production-units" label="تولید واقعی دوره" required inputMode="numeric"
      value={units} onChange={event=>setUnits(event.target.value)} error={form.fieldErrors.units}/>
    <TextField id="asset-production-evidence" label="مدرک تولید" required maxLength={240}
      value={evidence} onChange={event=>setEvidence(event.target.value)} error={form.fieldErrors.evidence}/>
    <Button className="justify-self-start" variant="soft" icon={detailIcon('status')} busy={form.busy} onClick={save}>
      {item?'اصلاح تولید دوره':'ثبت تولید دوره'}
    </Button>
    <FormMessage>{form.formError}</FormMessage>
  </div>;
}

function DepreciationPeriod({position,onChanged}:{position:AssetPosition;onChanged:()=>void}){
  const {company:{company_id:id},can}=useCompany(),{year:activeYear}=useCompanyPeriod();
  const assetId=position.asset.id;
  const [month,setMonth]=useState(Number(latinDigits(journalDateInput()).split('/')[1]));
  const year=String(activeYear??latinDigits(journalDateInput()).split('/')[0]);
  const numericYear=Number(latinDigits(year)),valid=/^\d{1,4}$/.test(latinDigits(year))&&numericYear>0;
  const record=useResource(valid&&position.commissioning?`asset-depreciation:${id}:${assetId}:${numericYear}:${month}`:null,async signal=>{try{return await fixedAssetsApi.depreciation(id,assetId,numericYear,month,signal);}catch(error){if(isApiError(error)&&error.status===404)return null;throw error;}});
  const byUnits=position.commissioning?.method==='units_of_production';
  const production=useResource(byUnits&&valid&&!position.retired_on&&record.data?.journal.status!=='posted'
    ?`asset-production:${id}:${assetId}:${numericYear}:${month}`:null,
    signal=>fixedAssetsApi.production(id,assetId,numericYear,month,signal));
  const stale=!!record.data&&!!production.data&&record.data.quote.production_version!==production.data.version;
  const preview=useResource(valid&&position.commissioning&&!position.retired_on&&
    (record.data===null||stale)&&(!byUnits||production.data)?`asset-depreciation-quote:${id}:${assetId}:${numericYear}:${month}:${position.accumulated_irr}:${position.impairment_irr}:${production.data?.version??0}`:null,signal=>fixedAssetsApi.preview(id,assetId,numericYear,month,signal));
  const form=useFormSubmit('depreciation-prepare'),toast=useToast();
  const quote=stale?preview.data:record.data?.quote??preview.data;
  const canRecord=can('asset_depreciation','create')&&!position.retired_on;
  const canPrepare=canRecord&&can('journals','create');
  const periodKey=`${numericYear}:${month}`;
  async function prepare(){
    const result=await form.submit(()=>fixedAssetsApi.prepareDepreciation(id,assetId,numericYear,month,record.data?.journal.version??null));
    if(result){record.setData(result);toast.success('پیش‌نویس استهلاک آماده شد.');}
  }
  return <Panel className="grid gap-3"><PanelTitle>استهلاک دوره مالی</PanelTitle>
    {!position.commissioning?<p className="text-sm text-muted">ابتدا بهره‌برداری و مبنای استهلاک را ثبت کنید.</p>:<>
      <div className="grid gap-3 sm:grid-cols-2"><SelectField id="asset-depreciation-month" label="ماه دوره مالی" value={String(month)} options={Array.from({length:12},(_,i)=>({value:String(i+1),label:toPersianDigits(String(i+1))}))} onChange={event=>{setMonth(Number(event.target.value));form.clearErrors();}}/></div>
      {production.error&&<ErrorState message={errorMessage(production.error)}
        action={<Button onClick={production.reload}>تلاش مجدد</Button>}/>}
      {canRecord&&production.data!==undefined&&!production.error&&
        <ProductionForm key={`${periodKey}:${production.data?.version??0}`} item={production.data}
          onSave={async body=>{
            const saved=await fixedAssetsApi.saveProduction(id,assetId,numericYear,month,body);
            production.setData(saved);
            toast.success('تولید دوره ثبت شد.');
          }}/>}
      {byUnits&&production.data===null&&<p className="text-sm text-muted">برای محاسبه استهلاک، تولید دوره را ثبت کنید.</p>}
      {stale&&<p className="text-sm text-warning">تولید دوره تغییر کرده است. پیش‌نویس را دوباره آماده کنید.</p>}
      {record.loading||production.loading||preview.loading?<SkeletonRows/>:record.error?<ErrorState message={errorMessage(record.error)} action={<Button onClick={record.reload}>تلاش مجدد</Button>}/>:preview.error?<ErrorState message={errorMessage(preview.error)} action={<Button onClick={preview.reload}>تلاش مجدد</Button>}/>:quote?<QuoteSummary quote={quote}/>:position.retired_on&&<p className="text-sm text-muted">دارایی خارج شده است. می‌توانید سند دوره‌های ثبت‌شده را مشاهده کنید.</p>}
      {record.data&&!stale&&!production.error&&!production.loading&&<><Badge tone={record.data.journal.status==='posted'?'success':'warning'}>{record.data.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس سند'}</Badge><JournalPostingReview journal={record.data.journal}/><DetailActions>{record.data.journal.status==='draft'&&canPrepare&&<Button icon={detailIcon('refresh')} variant="soft" busy={form.busy} onClick={prepare}>بازآماده‌سازی</Button>}<AssetPosting journal={record.data.journal} onPost={()=>fixedAssetsApi.postDepreciation(id,assetId,numericYear,month,record.data!.journal)} onSaved={()=>{record.reload();onChanged();toast.success('استهلاک ثبت قطعی شد.');}}/></DetailActions></>}
      {(!record.data||stale)&&quote&&!record.loading&&BigInt(quote.depreciation_irr)>0n&&canPrepare&&<Button icon={detailIcon('edit')} className="justify-self-start" busy={form.busy} onClick={prepare}>آماده‌سازی پیش‌نویس استهلاک</Button>}
      <FormMessage>{form.formError}</FormMessage>
    </>}
  </Panel>;
}
