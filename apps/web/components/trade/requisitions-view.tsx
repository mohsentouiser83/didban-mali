'use client';
import { ShoppingCartIcon } from '@phosphor-icons/react/dist/csr/ShoppingCart';
import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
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
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { replenishmentApi, type Requisition, type SupplierQuote } from '@/lib/api/replenishment';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

const labels={pending:'در انتظار بررسی',converted:'تبدیل به سفارش',dismissed:'رد‌شده'};

export function RequisitionsView(){
  const {company:{company_id:id},can}=useCompany();
  const [page,setPage]=useState(0);
  const [selected,setSelected]=useState<Requisition|null>(null);
  const result=useResource(`requisitions:${id}:${page}`,(signal)=>replenishmentApi.list(id,page*25,signal));
  const items=useResource(can('items','view')?`requisition-items:${id}`:null,(signal)=>masterApi.list(id,'item',signal));
  const warehouses=useResource(can('warehouses','view')?`requisition-warehouses:${id}`:null,(signal)=>masterApi.list(id,'warehouse',signal));
  return <>
    <PageHeader icon={<ShoppingCartIcon size={24}/>} title="درخواست‌های خرید"/>
    <Panel className="flex flex-col gap-3">
      {result.loading?<SkeletonRows/>:result.error?<ErrorState message={errorMessage(result.error)}/>:<Table stickyFirstColumn caption="درخواست‌های خرید" emptyContent={<EmptyState icon={<ShoppingCartIcon size={40} weight="duotone"/>} title="درخواست خریدی ثبت نشده است"/>}><THead><tr><TH>کالا</TH><TH>انبار</TH><TH>تاریخ</TH><TH>مقدار</TH><TH>وضعیت</TH><TH>بررسی</TH></tr></THead><tbody>{result.data?.length ? result.data.slice(0,25).map((row)=><TR key={row.id}><TD>{items.data?.find((x)=>x.id===row.item_id)?.name ?? row.item_id}</TD><TD>{warehouses.data?.find((x)=>x.id===row.warehouse_id)?.name ?? row.warehouse_id}</TD><TD>{formatDate(row.order_date)}</TD><TD>{formatOrderQuantity(row.quantity)}</TD><TD><Badge tone={row.status==='converted'?'success':'neutral'}>{labels[row.status]}</Badge></TD><TD><Button variant="ghost" onClick={()=>setSelected(row)}>جزئیات</Button></TD></TR>) : null}</tbody></Table>}
      {page>0 || (result.data?.length ?? 0)>25?<nav className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={()=>setPage(page-1)}>قبلی</Button><Button variant="secondary" disabled={(result.data?.length ?? 0)<=25} onClick={()=>setPage(page+1)}>بعدی</Button></nav>:null}
    </Panel>
    <DialogPresence>{selected?<RequisitionReview key={selected.id} record={selected} onClose={()=>setSelected(null)} onUpdated={(row)=>{setSelected(row);result.reload();}}/>:null}</DialogPresence>
  </>;
}

function RequisitionReview({record,onClose,onUpdated}:{record:Requisition;onClose:()=>void;onUpdated:(record:Requisition)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [addingQuote,setAddingQuote]=useState(false);
  const [choice,setChoice]=useState<SupplierQuote|null>(null);
  const [action,setAction]=useState<'convert'|'dismiss'|'convert_quote'|null>(null);
  const [party,setParty]=useState('');
  const [price,setPrice]=useState('');
  const [reason,setReason]=useState('');
  const {busy,formError,submit,reject,fieldErrors}=useFormSubmit('requisition');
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
  return <Dialog open placement="end" title="بررسی درخواست خرید" onClose={()=>{if(!busy)onClose();}}>
    <div className="flex flex-col gap-4">
      <p>{formatOrderQuantity(record.quantity)} · {formatDate(record.order_date)} · {labels[record.status]}</p>
      {record.purchase_order_id?<ButtonLink href={`/companies/${id}/purchases/${record.purchase_order_id}`}>مشاهدهٔ سفارش خرید</ButtonLink>:null}
      {record.dismissal_reason?<p>{record.dismissal_reason}</p>:null}
      {quotes.loading?<SkeletonRows/>:quotes.error?<ErrorState message={errorMessage(quotes.error)}/>:<Table stickyFirstColumn caption="مقایسه پیشنهاد تأمین‌کنندگان" emptyContent={<EmptyState title="پیشنهاد تأمین‌کننده ثبت نشده است." />}><THead><tr><TH>تأمین‌کننده</TH><TH>مرجع</TH><TH>قیمت واحد</TH><TH>جمع</TH><TH>اعتبار تا</TH><TH>انتخاب</TH></tr></THead><tbody>{quotes.data?.quotes.length ? quotes.data.quotes.map((quote)=><TR key={quote.id}><TD>{quote.supplier_name}</TD><TD>{quote.reference}</TD><TD>{formatOrderAmount(quote.unit_price_irr)}</TD><TD>{formatOrderAmount(quote.total_irr)}</TD><TD>{formatDate(quote.valid_until)}</TD><TD>{canReview&&quote.date_status==='valid'?<Button variant={choice?.id===quote.id?'primary':'secondary'} onClick={()=>{setChoice(quote);setAction('convert_quote');}}>انتخاب</Button>:'—'}</TD></TR>) : null}</tbody></Table>}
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
  </Dialog>;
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
