'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { fxRatesApi, type FxRate, type FxRateProposal } from '@/lib/api/fx-rates';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { latinDigits } from '@/lib/journal-format';
import { formatOrderQuantity } from '@/lib/trade-orders';

export function FxRateFields({prefix,currency,rate,setCurrency,setRate,date,fixedCurrency=false,optionalRate=false,rateField="rate_version",rateError,rateLabel,inSummary,disabled}:{inSummary?:boolean;disabled?:boolean;fixedCurrency?:boolean;optionalRate?:boolean;rateField?:string;rateError?:string;rateLabel?:string;prefix:string;currency:string;rate:FxRate|null;setCurrency:(value:string)=>void;setRate:(value:FxRate|null)=>void;date:string|null}){
  const {company:{company_id:id},can}=useCompany();
  const [dialog,setDialog]=useState<'manual'|'proposal'|null>(null);
  const allowed = can('currencies', 'view') && can('exchange_rates', 'view');
  const currencies=useResource(allowed?`fx-currencies:${id}`:null,(signal)=>masterApi.currencies(id,signal));
  const rates=useResource(allowed&&currency&&currency!=='IRR'?`fx-rates:${id}:${currency}`:null,(signal)=>fxRatesApi.list(id,currency,signal));
  const proposal=useResource(allowed&&currency&&date?`fx-proposal:${id}:${currency}:${date}`:null,(signal)=>fxRatesApi.proposal(id,currency,date!,signal));
  const eligible=(rates.data??[]).filter((row)=>date&&row.effective_date<=date);
  const source=currencies.data?.find(row=>row.code===currency)?.default_rate_source??'';
  if(!allowed)return null;
  const selected = eligible.find(row => row.effective_date === rate?.effective_date && row.version === rate?.version) ?? rate;
  return <div className={inSummary && currency ? "col-span-full grid gap-2 sm:grid-cols-2" : "min-w-0 space-y-3"}>
    <SelectField id={`${prefix}-currency_code`} label="ارز سند" disabled={fixedCurrency || disabled} value={currency} options={[{value:'',label:'ریال'},...(currencies.data??[]).filter((row)=>row.code!=='IRR').map((row)=>({value:row.code,label:`${row.name} · ${row.code}`}))]} onChange={(e)=>{setCurrency(e.target.value);setRate(null);setDialog(null);}}/>
    {currency?<>
      <SelectField id={`${prefix}-${rateField}`} error={rateError} label={rateLabel??(optionalRate?"نسخه نرخ (در صورت نیاز)":"نسخه نرخ ثبت‌شده")} required={!optionalRate} value={rate?`${rate.effective_date}:${rate.version}`:''} placeholder="انتخاب نرخ" options={eligible.map((row)=>({value:`${row.effective_date}:${row.version}`,label:`${formatDate(row.effective_date)} · ${formatOrderQuantity(row.rate_irr)} ریال · نسخه ${row.version}`}))} disabled={rates.loading || disabled} onChange={(e)=>setRate(eligible.find((row)=>`${row.effective_date}:${row.version}`===e.target.value)??null)}/>
      {selected && <p className="col-span-full text-sm text-muted">منبع {selected.source}{selected.source_evidence && ` · ${selected.source_evidence}`}</p>}
      {can('exchange_rates','edit')&&date&&!disabled?<div className="col-span-full flex flex-wrap gap-2">
        {proposal.data?.proposed_rate_irr?<Button type="button" variant="secondary" onClick={()=>setDialog('proposal')}>تأیید نرخ پیشنهادی {formatOrderQuantity(proposal.data.proposed_rate_irr)} ریال</Button>:null}
        <Button type="button" variant="secondary" onClick={()=>setDialog('manual')}>ثبت و تأیید نرخ دستی</Button>
      </div>:null}
      <DialogPresence>{dialog&&date?<RateConfirmationDialog key={`${currency}:${date}:${dialog}`} currency={currency} date={date} defaultSource={source} proposal={dialog==='proposal'?proposal.data??null:null} onClose={()=>setDialog(null)} onSaved={(saved)=>{setRate(saved);setDialog(null);rates.reload();proposal.reload();}}/>:null}</DialogPresence>
      {rates.error?<FormMessage>{errorMessage(rates.error)}</FormMessage>:null}
      {proposal.error?<FormMessage>{errorMessage(proposal.error)}</FormMessage>:null}
    </>:null}
    {currencies.error?<FormMessage>{errorMessage(currencies.error)}</FormMessage>:null}
  </div>;
}

function RateConfirmationDialog({currency,date,defaultSource,proposal,onClose,onSaved}:{currency:string;date:string;defaultSource:string;proposal:FxRateProposal|null;onClose:()=>void;onSaved:(rate:FxRate)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [rate,setRate]=useState(''),[source,setSource]=useState(defaultSource),[evidence,setEvidence]=useState(''),[reason,setReason]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('confirm-fx-rate');
  const manual=!proposal;
  async function save(){
    const normalized=latinDigits(rate.trim()).replace(/٫/g,'.');
    if(manual&&(!/^\d{1,20}(?:\.\d{1,10})?$/.test(normalized)||/^0+(?:\.0+)?$/.test(normalized)))return reject({rate_irr:'نرخ مثبت و معتبر را وارد کنید.'});
    const errors: Record<string, string> = {};
    if (manual && !source.trim()) errors.source = 'منبع نرخ را وارد کنید.';
    if (!evidence.trim()) errors.evidence = 'مدرک نرخ را وارد کنید.';
    if (!reason.trim()) errors.reason = 'دلیل تأیید را وارد کنید.';
    if (Object.keys(errors).length) return reject(errors);
    if(!manual&&(!proposal?.proposed_effective_date||!proposal.proposed_version||!proposal.proposed_source))return reject({evidence:'نرخ پیشنهادی در دسترس نیست.'});
    const confirmed=await submit(()=>fxRatesApi.confirm(id,currency,{
      target_date:date,source:manual?source.trim():proposal!.proposed_source!,evidence:evidence.trim(),reason:reason.trim(),
      ...(manual?{rate_irr:normalized}:{rate_effective_date:proposal!.proposed_effective_date!,rate_version:proposal!.proposed_version!}),
    }));
    if(confirmed)onSaved(confirmed);
  }
  return <Dialog open title={manual?'ثبت و تأیید نرخ دستی':'تأیید نرخ پیشنهادی'} onClose={()=>{if(!busy)onClose();}} headerActions={<Button type="button" busy={busy} onClick={()=>void save()}>ثبت تأیید نرخ</Button>}>
    <div className="space-y-3"><p>{currency} · {formatDate(date)}</p>
      {manual?<><TextField id="confirm-fx-rate-rate_irr" label="نرخ ریالی" required ltr value={rate} onChange={e=>setRate(e.target.value)} error={fieldErrors.rate_irr}/><TextField id="confirm-fx-rate-source" label="منبع نرخ" required maxLength={120} value={source} onChange={e=>setSource(e.target.value)} error={fieldErrors.source}/></>:<p>{formatOrderQuantity(proposal!.proposed_rate_irr!)} ریال · {formatDate(proposal!.proposed_effective_date!)} · نسخه {proposal!.proposed_version} · {proposal!.proposed_source}</p>}
      <TextField id="confirm-fx-rate-evidence" label="مدرک نرخ" required maxLength={500} value={evidence} onChange={e=>setEvidence(e.target.value)} error={fieldErrors.evidence}/>
      <TextField id="confirm-fx-rate-reason" label="دلیل تأیید" required maxLength={500} value={reason} onChange={e=>setReason(e.target.value)} error={fieldErrors.reason}/>
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
