'use client';

import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { purchaseInvoicePostingApi, type TradeDocument, type TradePostingScope } from '@/lib/api/trade-documents';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';

const statusLabels={matched:'تطبیق‌شده',needs_review:'نیازمند بازبینی',posted:'ثبت قطعی',withdrawn:'ابطال‌شده'};
const quantity=(value:string|number|null)=>value===null?'—':formatOrderQuantity(String(value));
const amount=(value:string|number|null)=>value===null?'—':formatOrderAmount(String(value));
function blockingMessage(reason:string|null){
  if(!reason)return 'تطبیق سفارش و رسید را بررسی کنید.';
  if(reason.includes('price differs'))return 'قیمت واحد فاکتور با سفارش یکسان نیست.';
  if(reason.includes('receipt')||reason.includes('match'))return 'مقدار و رسید‌های ثبت قطعی مرتبط برای تطبیق کامل را بررسی کنید.';
  return 'اطلاعات فاکتور نیازمند بازبینی است.';
}

export function PurchaseInvoiceMatchingPanel({scope,invoice,onWithdrawn}:{scope:TradePostingScope;invoice:TradeDocument;onWithdrawn:()=>void}){
  const {can}=useCompany();
  const [withdrawing,setWithdrawing]=useState(false);
  const review=useResource(can('purchasing','view')?`purchase-match-review:${scope.companyId}:${invoice.id}:${invoice.status}`:null,(signal)=>purchaseInvoicePostingApi.matchReview(scope,invoice.id,signal));
  const result=review.data;
  const labels=new Map(invoice.lines.filter(line => !line.asset_category_id).map(line=>[line.id,line.item_name]));
  if(!can('purchasing','view'))return null;
  const assetOnly = !labels.size;
  return <Panel className="space-y-3" aria-label="تطبیق سه‌طرفه فاکتور خرید">
    <div className="flex flex-wrap justify-between gap-2"><PanelTitle>{assetOnly ? "وضعیت خرید دارایی" : "تطبیق سفارش، رسید و فاکتور"}</PanelTitle><Button variant="ghost" onClick={review.reload} disabled={review.loading}>بازخوانی تطبیق</Button></div>
    {review.loading?<SkeletonRows/>:review.error?<ErrorState message={errorMessage(review.error)}/>:result?<>
      <div className="flex flex-wrap gap-2 items-center"><Badge tone={result.match_status==='matched'||result.match_status==='posted'?'success':'neutral'}>{assetOnly && result.match_status === "matched" ? "پیش‌نویس" : statusLabels[result.match_status]}</Badge>{result.match_status==='needs_review'?<FormMessage tone="warning">{blockingMessage(result.blocking_reason)}</FormMessage>:null}{result.match_status==='withdrawn'&&result.blocking_reason?<p className="text-sm">دلیل ابطال {result.blocking_reason}</p>:null}</div>
      {!assetOnly && <Table caption="قیمت و مقدار سفارش، رسید و فاکتور"><THead><tr><TH>کالا</TH><TH>مقدار سفارش</TH><TH>مقدار فاکتور</TH><TH>قیمت سفارش</TH><TH>قیمت فاکتور</TH><TH>رسید مرتبط</TH><TH>مقدار تطبیق</TH><TH>مقدار دریافت‌شده</TH><TH>ارزش دریافت</TH></tr></THead><tbody>{result.lines.filter(line => labels.has(line.invoice_line_id)).flatMap(line=>(line.matches.length?line.matches:[null]).map((match,index)=><TR key={`${line.invoice_line_id}:${match?.receipt_line_id??index}`}><TD>{labels.get(line.invoice_line_id)??line.invoice_line_id}</TD><TD>{quantity(line.ordered_quantity)}</TD><TD>{quantity(line.quantity)}</TD><TD>{amount(line.order_unit_price_irr)}</TD><TD>{amount(line.unit_price_irr)}</TD><TD>{match?.posted_receipt_id?<TableDataLink href={`/companies/${scope.companyId}/purchases/${scope.orderId}/documents/movement/${match.posted_receipt_id}`}>{match.receipt_date?formatDate(match.receipt_date):'رسید'} · {match.posted_receipt_id.slice(0,8)}</TableDataLink>:match?'رسید ثبت قطعی نشده':'بدون رسید'}</TD><TD>{quantity(match?.requested_quantity??null)}</TD><TD>{quantity(match?.received_quantity??null)}</TD><TD>{amount(match?.received_value_irr??null)}</TD></TR>))}</tbody></Table>}
    </>:null}
    {invoice.status==='draft'&&can('purchasing','approve')?<Button variant="secondary" onClick={()=>setWithdrawing(true)}>ابطال پیش‌نویس فاکتور</Button>:null}
    <DialogPresence>{withdrawing?<WithdrawDialog scope={scope} invoice={invoice} onClose={()=>setWithdrawing(false)} onSaved={()=>{setWithdrawing(false);review.reload();onWithdrawn();}}/>:null}</DialogPresence>
  </Panel>;
}

function WithdrawDialog({scope,invoice,onClose,onSaved}:{scope:TradePostingScope;invoice:TradeDocument;onClose:()=>void;onSaved:()=>void}){
  const [reason,setReason]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('withdraw-invoice');
  async function save(){
    if(!reason.trim())return reject({reason:'دلیل ابطال را وارد کنید.'});
    const result=await submit(()=>purchaseInvoicePostingApi.withdraw(scope,invoice.id,{version:invoice.version,reason:reason.trim()}));
    if(result)onSaved();
  }
  return <Dialog open title="ابطال پیش‌نویس فاکتور خرید" onClose={()=>{if(!busy)onClose();}} headerActions={<Button variant="destructive" busy={busy} onClick={()=>void save()}>تأیید ابطال نسخهٔ {invoice.version}</Button>}><div className="space-y-3"><TextField id="withdraw-invoice-reason" label="دلیل ابطال" required maxLength={500} value={reason} onChange={(e)=>setReason(e.target.value)} error={fieldErrors.reason}/><FormMessage>{formError}</FormMessage></div></Dialog>;
}
