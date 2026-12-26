'use client';

import { DocumentsIcon as FilesIcon } from '@solar-icons/react/line-duotone/documents';
import { HourglassIcon } from '@solar-icons/react/line-duotone/hourglass';
import { CartLargeIcon as ShoppingCartIcon } from '@solar-icons/react/bold-duotone/cart-large';
import { UsersGroupTwoRoundedIcon as UsersIcon } from '@solar-icons/react/line-duotone/users-group-two-rounded';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { TagIcon } from '@solar-icons/react/line-duotone/tag';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { salesQuotesApi, type SalesQuote } from '@/lib/api/sales-quotes';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';

export function SalesQuotesView() {
  const {company:{company_id:id},can}=useCompany();
  const [page,setPage]=useState(0);
  const [selected,setSelected]=useState<SalesQuote|null>(null);
  const [initialQuote,setInitialQuote]=useState(useSearchParams().get('quote'));
  const initial=useResource(initialQuote?`sales-quote:${id}:${initialQuote}`:null,signal=>salesQuotesApi.get(id,initialQuote!,signal));
  const active=selected??initial.data;
  const quotes=useResource(`quotes:${id}:${page}`,(signal)=>salesQuotesApi.list(id,page*25,signal));
  const parties=useResource(can('counterparties','view')?`quote-customers:${id}`:null,(signal)=>masterApi.list(id,'counterparty',signal));
  const items=useResource(can('items','view')?`quote-items:${id}`:null,(signal)=>masterApi.stockItems(id, signal));
  return <>
    <PageHeader icon={<TagIcon size={24}/>} title="پیش‌فاکتورهای فروش"
      actions={can('sales_quotes','create') && <ButtonLink variant="primary" href={`/companies/${id}/trade/new?type=quote`}>پیش‌فاکتور جدید</ButtonLink>}/>
    <Panel className="flex flex-col gap-3">
      {quotes.loading?<SkeletonRows/>:quotes.error?<ErrorState message={errorMessage(quotes.error)}/>:<Table stickyFirstColumn caption="پیش‌فاکتورهای فروش"
        statistics={{ page: true, metrics: [
          { label: 'تعداد پیش‌فاکتورها', kind: 'count', icon: FilesIcon },
          { label: 'تبدیل به سفارش', kind: 'count', icon: ShoppingCartIcon, group: 'converted' },
          { label: 'بدون سفارش', kind: 'count', icon: HourglassIcon, group: 'quote' },
          { label: 'مشتریان متمایز', kind: 'distinct', icon: UsersIcon, by: 'customer' },
        ] }} emptyContent={<EmptyState icon={<TagIcon size={40}/>} title="پیش‌فاکتوری ثبت نشده است"/>}><THead><tr><TH>مشتری</TH><TH>شماره پیش‌فاکتور</TH><TH>تاریخ پیش‌فاکتور</TH><TH>اعتبار تا</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{quotes.data?.length ? quotes.data.slice(0,25).map((quote)=><TR key={quote.id} statistics={{ groups: [quote.order_id ? 'converted' : 'quote'], ids: { customer: quote.customer_id } }} detail={() => setSelected(quote)}><TD>{parties.data?.find((party)=>party.id===quote.customer_id)?.name ?? quote.customer_id}</TD><TD><bdi dir="ltr">{quote.number ?? '—'}</bdi></TD><TD>{formatDate(quote.quoted_on)}</TD><TD>{formatDate(quote.valid_until)}</TD><TD>{quote.order_id?'تبدیل به سفارش':'پیش‌فاکتور'}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${quote.number??quote.id}`} actions={[{ id: 'details', label: "جزئیات", onSelect: ()=>setSelected(quote) }]}/></TD></TR>) : null}</tbody></Table>}
      {page>0||(quotes.data?.length??0)>25?<nav aria-label="صفحه‌های پیش‌فاکتور" className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={()=>setPage(page-1)}>قبلی</Button><Button variant="secondary" disabled={(quotes.data?.length??0)<=25} onClick={()=>setPage(page+1)}>بعدی</Button></nav>:null}
    </Panel>
    {initialQuote&&!active&&initial.loading?<SkeletonRows rows={2}/>:initialQuote&&!active&&initial.error?<ErrorState message={errorMessage(initial.error)}/>:null}
    <DialogPresence>{active?<QuoteReview quote={active} names={new Map((items.data??[]).map((item)=>[item.id,item.name]))} onClose={()=>{setSelected(null);setInitialQuote(null);}} onUpdated={(quote)=>{setSelected(quote);quotes.reload();}}/>:null}</DialogPresence>
  </>;
}

function QuoteReview({quote,names,onClose,onUpdated}:{quote:SalesQuote;names:Map<string,string>;onClose:()=>void;onUpdated:(quote:SalesQuote)=>void}) {
  const {company:{company_id:id},can}=useCompany();
  const [date,setDate]=useState(journalDateInput);
  const [evidence,setEvidence]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('quote-review');
  async function convert() {
    const orderDate=journalDateToIso(date);
    if(!orderDate||!evidence.trim())return reject({...(!orderDate?{order_date:'تاریخ معتبر وارد کنید.'}:{}),...(!evidence.trim()?{acceptance_evidence:'مدرک پذیرش را وارد کنید.'}:{})});
    const result=await submit(()=>salesQuotesApi.convert(id,quote,orderDate,evidence.trim()));
    if(result)onUpdated(result);
  }
  const canConvert = !quote.order_id && can('sales_quotes','create') && can('sales_quotes','approve');
  return <Dialog open title="بازبینی پیش‌فاکتور" placement="end" onClose={()=>{if(!busy)onClose();}}
    headerActions={canConvert && <Button busy={busy} onClick={()=>void convert()}>تبدیل به سفارش فروش</Button>}>
    <div className="flex flex-col gap-4">
      <p>{formatDate(quote.quoted_on)} · اعتبار تا {formatDate(quote.valid_until)}</p>
      <Table caption="اقلام پیش‌فاکتور"><THead><tr><TH>کالا</TH><TH>مقدار</TH><TH>قیمت واحد</TH></tr></THead><tbody>{quote.lines.map((line,index)=><TR key={index}><TD>{names.get(line.item_id)??line.item_id}</TD><TD>{formatOrderQuantity(line.quantity)}</TD><TD>{formatOrderAmount(line.unit_price_irr)}</TD></TR>)}</tbody></Table>
      {quote.order_id?<><p>{quote.acceptance_evidence}</p><ButtonLink href={`/companies/${id}/sales/${quote.order_id}`}>مشاهدهٔ سفارش فروش</ButtonLink></>:canConvert?<>
        <TextField id="quote-review-order_date" label="تاریخ سفارش (شمسی)" calendar required ltr value={date} onChange={(event)=>setDate(event.target.value)} error={fieldErrors.order_date}/>
        <TextField id="quote-review-acceptance_evidence" label="مدرک پذیرش مشتری" required value={evidence} onChange={(event)=>setEvidence(event.target.value)} error={fieldErrors.acceptance_evidence}/>
        <FormMessage>{formError}</FormMessage>
      </>:null}
    </div>
  </Dialog>;
}
