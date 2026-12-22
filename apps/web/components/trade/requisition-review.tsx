'use client';
import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField, Radio } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { usePurchaseRequisition } from '@/hooks/use-purchase-workflow';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { replenishmentApi, type Requisition, type SupplierQuote } from '@/lib/api/replenishment';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

const labels={pending:'در انتظار بررسی',converted:'تبدیل به سفارش',dismissed:'رد‌شده'};

export function RequisitionReview({recordId,onClose,onUpdated}:{recordId:string;onClose:()=>void;onUpdated:()=>void}){
  const resource=usePurchaseRequisition(recordId);
  const form=useFormSubmit('requisition');
  return <Dialog open placement="end" title="بررسی درخواست خرید" onClose={()=>{if(!form.busy)onClose();}} returnFocusFallback={focusPurchaseStatus}>
    {resource.loading?<SkeletonRows/>:resource.error||!resource.data?<ErrorState message={errorMessage(resource.error)} action={<Button variant="secondary" onClick={resource.reload}>تلاش دوباره</Button>}/>:<RequisitionReviewContent record={resource.data} form={form} onUpdated={row=>{resource.setData(row);onUpdated();}}/>}
  </Dialog>;
}

function focusPurchaseStatus(){
  return document.getElementById('purchase-status');
}

function RequisitionReviewContent({record,form,onUpdated}:{record:Requisition;form:ReturnType<typeof useFormSubmit>;onUpdated:(record:Requisition)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [addingQuote,setAddingQuote]=useState(false);
  const [choice,setChoice]=useState<SupplierQuote|null>(null);
  const [action,setAction]=useState<'convert'|'dismiss'|'convert_quote'|null>(null);
  const [party,setParty]=useState('');
  const [price,setPrice]=useState('');
  const [reason,setReason]=useState('');
  const {busy,formError,submit,reject,fieldErrors}=form;
  const quotes=useResource(can('counterparties','view')?`supplier-quotes:${id}:${record.id}:${record.version}`:null,(signal)=>replenishmentApi.quotes(id,record.id,signal));
  const parties=useResource(can('counterparties','view')?`requisition-parties:${id}`:null,(signal)=>masterApi.list(id,'counterparty',signal));
  const canReview=can('purchasing','approve') && record.status==='pending';
  async function review(){
    if(!action)return;
    if(action==='dismiss'&&!reason.trim())return reject({reason:'دلیل رد را وارد کنید.'});
    if(action==='convert'&&(!party||parseOrderDecimal(price)===null))return reject({counterparty_id:'تأمین‌کننده و قیمت را بررسی کنید.'});
    if(action==='convert_quote'&&(!choice||!quotes.data||!reason.trim()))return reject({reason:'پیشنهاد و دلیل انتخاب را بررسی کنید.'});
    const result=await submit(()=>replenishmentApi.review(id,record,action==='dismiss'?{action,reason:reason.trim()}:action==='convert_quote'?{action,quote_id:choice!.id,comparison_digest:quotes.data!.comparison_digest,reason:reason.trim()}:{action,counterparty_id:party,unit_price_irr:parseOrderDecimal(price)!}));
    if(result)onUpdated(result);
  }
  return <>
    <div className="flex flex-col gap-4">
      <p>{formatOrderQuantity(record.quantity)} · {formatDate(record.order_date)} · {labels[record.status]}</p>
      {record.purchase_order_id?<ButtonLink href={`/companies/${id}/purchases/${record.purchase_order_id}`}>مشاهدهٔ سفارش خرید</ButtonLink>:null}
      {record.dismissal_reason?<p>{record.dismissal_reason}</p>:null}
      {quotes.loading?<SkeletonRows/>:quotes.error?<ErrorState message={errorMessage(quotes.error)}/>:<Table stickyFirstColumn caption="مقایسه پیشنهاد تأمین‌کنندگان" emptyContent={<EmptyState title="پیشنهاد تأمین‌کننده ثبت نشده است." />}><THead><tr><TH>تأمین‌کننده</TH><TH>مرجع</TH><TH>قیمت واحد</TH><TH>جمع</TH><TH>اعتبار تا</TH><TH>انتخاب</TH></tr></THead><tbody>{quotes.data?.quotes.length ? quotes.data.quotes.map((quote)=><TR key={quote.id}><TD>{quote.supplier_name}</TD><TD>{quote.reference}{quote.number && <> · <bdi dir="ltr">{quote.number}</bdi></>}</TD><TD>{formatOrderAmount(quote.unit_price_irr)}</TD><TD>{formatOrderAmount(quote.total_irr)}</TD><TD>{formatDate(quote.valid_until)}</TD><TD>{canReview&&quote.date_status==='valid'?<label className="inline-flex min-h-11 items-center gap-2"><Radio name="requisition-supplier-quote" aria-label={`انتخاب پیشنهاد ${quote.supplier_name}`} checked={choice?.id===quote.id} onChange={()=>{setChoice(quote);setAction('convert_quote');}}/><span>انتخاب</span></label>:'—'}</TD></TR>) : null}</tbody></Table>}
      {record.status==='pending'&&can('purchasing','create')&&can('counterparties','view')?<Button variant="secondary" onClick={()=>setAddingQuote(true)}>ثبت پیشنهاد تأمین‌کننده</Button>:null}
      {canReview?<div className="flex flex-col gap-3">
        <div className="flex flex-wrap gap-2" role="group" aria-label="تصمیم درباره درخواست خرید">
          <Button variant={action==='convert'?'soft':'secondary'} aria-pressed={action==='convert'} disabled={busy} onClick={()=>setAction('convert')}>تبدیل مستقیم به سفارش</Button>
          {choice&&<Button variant={action==='convert_quote'?'soft':'secondary'} aria-pressed={action==='convert_quote'} disabled={busy} onClick={()=>setAction('convert_quote')}>تبدیل پیشنهاد منتخب</Button>}
          <Button variant={action==='dismiss'?'soft':'destructive'} aria-pressed={action==='dismiss'} disabled={busy} onClick={()=>setAction('dismiss')}>رد درخواست</Button>
        </div>
        {action&&<>
        {action==='convert'?<>
          <SelectField id="requisition-counterparty_id" label="تأمین‌کننده" required value={party} placeholder="انتخاب" options={(parties.data??[]).filter((x)=>x.is_active).map((x)=>({value:x.id,label:x.name}))} onChange={(e)=>setParty(e.target.value)} error={fieldErrors.counterparty_id}/>
          <AmountField id="requisition-unit_price_irr" label="قیمت واحد (ریال)" required value={price} onValueChange={setPrice}/>
        </>:<TextField id="requisition-reason" label="دلیل تصمیم" required value={reason} onChange={(e)=>setReason(e.target.value)} error={fieldErrors.reason}/>}
        <FormMessage>{formError}</FormMessage>
        <Button busy={busy} onClick={()=>void review()}>{action==='dismiss'?'تأیید رد درخواست':'تأیید تبدیل به سفارش'}</Button>
        </>}
      </div>:null}
    </div>
    <DialogPresence>{addingQuote?<SupplierQuoteForm record={record} onClose={()=>setAddingQuote(false)} onSaved={()=>{setAddingQuote(false);quotes.reload();}}/>:null}</DialogPresence>
  </>;
}

function SupplierQuoteForm({record,onClose,onSaved}:{record:Requisition;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const parties=useResource(`supplier-quote-parties:${id}`,(signal)=>masterApi.list(id,'counterparty',signal));
  const [supplier,setSupplier]=useState('');
  const [reference,setReference]=useState('');
  const [quoted,setQuoted]=useState(()=>journalDateInput(record.order_date));
  const [valid,setValid]=useState(()=>journalDateInput(record.order_date));
  const [delivery,setDelivery]=useState('');
  const [quantity,setQuantity]=useState(record.quantity);
  const [price,setPrice]=useState('');
  const [evidence,setEvidence]=useState('');
  const requestKey=useTradeDraftRequestKey();
  const {busy,formError,submit,reject,fieldErrors}=useFormSubmit('supplier-quote');
  async function save(){
    const quotedOn=journalDateToIso(quoted),validUntil=journalDateToIso(valid),expected=delivery?journalDateToIso(delivery):null,qty=parseOrderDecimal(quantity),unit=parseOrderDecimal(price);
    if(!supplier||!reference.trim()||!quotedOn||!validUntil||(delivery&&!expected)||qty===null||unit===null||!evidence.trim())return reject({evidence:'اطلاعات و تاریخ‌های پیشنهاد را بررسی کنید.'});
    const body={supplier_id:supplier,reference:reference.trim(),quoted_on:quotedOn,valid_until:validUntil,expected_delivery_date:expected,quantity:qty,unit_price_irr:unit,evidence:evidence.trim()};
    const result=await submit(()=>replenishmentApi.submitQuote(id,record.id,body,requestKey(body)));
    if(result)onSaved();
  }
  return <Dialog open title="پیشنهاد تأمین‌کننده" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت پیشنهاد</Button>}>
    <div className="flex flex-col gap-3">
      <SelectField id="supplier-quote-supplier_id" label="تأمین‌کننده" required value={supplier} placeholder="انتخاب" options={(parties.data??[]).filter((x)=>x.is_active).map((x)=>({value:x.id,label:x.name}))} onChange={(e)=>setSupplier(e.target.value)} error={fieldErrors.supplier_id}/>
      <TextField id="supplier-quote-reference" label="مرجع" required value={reference} onChange={(e)=>setReference(e.target.value)} error={fieldErrors.reference}/>
      <TextField calendar id="supplier-quote-quoted_on" label="تاریخ پیشنهاد" required value={quoted} onChange={(e)=>setQuoted(e.target.value)} error={fieldErrors.quoted_on}/>
      <TextField calendar id="supplier-quote-valid_until" label="اعتبار تا" required value={valid} onChange={(e)=>setValid(e.target.value)} error={fieldErrors.valid_until}/>
      <TextField calendar id="supplier-quote-expected_delivery_date" label="تاریخ مورد انتظار دریافت" value={delivery} onChange={(e)=>setDelivery(e.target.value)} error={fieldErrors.expected_delivery_date}/>
      <TextField id="supplier-quote-quantity" label="مقدار" required value={quantity} onChange={(e)=>setQuantity(e.target.value)} error={fieldErrors.quantity}/>
      <AmountField id="supplier-quote-unit_price_irr" label="قیمت واحد (ریال)" required value={price} onValueChange={setPrice} error={fieldErrors.unit_price_irr}/>
      <TextField id="supplier-quote-evidence" label="مدرک" required value={evidence} onChange={(e)=>setEvidence(e.target.value)} error={fieldErrors.evidence}/>
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
