'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { TextField, FormMessage } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { AmountField } from '@/components/ui/amount-field';
import { SkeletonRows, ErrorState } from '@/components/ui/states';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useCompany } from '@/components/workspace/company-access-provider';
import { financialReviewApi, type ReplenishmentComparison, type DiscountComparison } from '@/lib/api/financial-review';
import { replenishmentApi } from '@/lib/api/replenishment';
import { salesQuotesApi } from '@/lib/api/sales-quotes';
import { masterApi } from '@/lib/api/master-data';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';
import { amount, reviewLabel } from '@/lib/financial-review-format';
import { errorMessage } from '@/lib/api/messages';
import { ReviewLimits } from './financial-overview';
import { EvidenceLink } from './evidence-link';

export function ReplenishmentScenario({asOf}:{asOf:string}) {
  const {company,can}=useCompany();const id=company.company_id;
  const policies=useResource(`review-policies:${id}`,signal=>replenishmentApi.policies(id,signal));
  const items=useResource(can('items','view')?`review-items:${id}`:null,signal=>masterApi.list(id,'item',signal));
  const warehouses=useResource(can('warehouses','view')?`review-warehouses:${id}`:null,signal=>masterApi.list(id,'warehouse',signal));
  const [selected,setSelected]=useState('');
  const [date,setDate]=useState(journalDateInput(asOf));
  const [price,setPrice]=useState('');
  const [charge,setCharge]=useState('');
  const [arrival,setArrival]=useState('');
  const [result,setResult]=useState<ReplenishmentComparison>();
  const form=useFormSubmit('replenishment-scenario');
  const policy=policies.data?.find(row=>row.id===selected&&row.enabled);
  const name=(key:string)=>items.data?.find(row=>row.id===key)?.name??key;
  const warehouse=(key:string)=>warehouses.data?.find(row=>row.id===key)?.name??key;
  async function compare(){
    const iso=journalDateToIso(date), transfer=arrival?journalDateToIso(arrival):null;
    const parsedPrice=price?parseOrderDecimal(price):null, parsedCharge=charge?parseOrderDecimal(charge):null;
    if(!policy||!iso||(arrival&&!transfer)||(price&&!parsedPrice)||(charge&&!parsedCharge)){
      form.reject({...(!policy?{policy:'سیاست فعال را انتخاب کنید.'}:{}),...(!iso?{order_date:'تاریخ معتبر وارد کنید.'}:{}),...(arrival&&!transfer?{transfer_arrival_date:'تاریخ معتبر وارد کنید.'}:{}),...(price&&!parsedPrice?{purchase_unit_irr:'قیمت معتبر وارد کنید.'}:{}),...(charge&&!parsedCharge?{transfer_charge_irr:'مبلغ معتبر وارد کنید.'}:{})});return;
    }
    const value=await form.submit(()=>financialReviewApi.replenish(id,{item_id:policy.item_id,warehouse_id:policy.warehouse_id,branch_id:policy.branch_id,order_date:iso,purchase_unit_irr:parsedPrice,transfer_charge_irr:parsedCharge,transfer_arrival_date:transfer}));
    if(value)setResult(value);
  }
  return <>
    <Panel className="space-y-3"><PanelTitle>مقایسهٔ خرید، انتقال و توقف خرید</PanelTitle>
      {policies.loading?<SkeletonRows/>:policies.error?<ErrorState message={errorMessage(policies.error)} action={<Button onClick={policies.reload}>تلاش مجدد</Button>}/>:<SelectField id="replenishment-scenario-policy" label="سیاست تأمین کالا و انبار" required placeholder="انتخاب سیاست" options={(policies.data??[]).filter(row=>row.enabled).map(row=>({value:row.id,label:`${name(row.item_id)} · ${warehouse(row.warehouse_id)}`}))} value={selected} onChange={e=>{setSelected(e.target.value);setResult(undefined);}} error={form.fieldErrors.policy}/>}
      {policies.data&&!policies.data.some(row=>row.enabled)&&<p className="text-sm text-muted">سیاست تأمین فعالی در دسترس نیست.</p>}
      <div className="grid gap-3 sm:grid-cols-2"><TextField id="replenishment-scenario-order_date" label="تاریخ سفارش فرضی (شمسی)" calendar ltr required value={date} onChange={e=>{setDate(e.target.value);setResult(undefined);}} error={form.fieldErrors.order_date}/>
      <AmountField id="replenishment-scenario-purchase_unit_irr" label="بهای واحد خرید فرضی (ریال)" value={price} onValueChange={value=>{setPrice(value);setResult(undefined);}} error={form.fieldErrors.purchase_unit_irr}/>
      <AmountField id="replenishment-scenario-transfer_charge_irr" label="هزینه فرضی انتقال (ریال)" value={charge} onValueChange={value=>{setCharge(value);setResult(undefined);}} error={form.fieldErrors.transfer_charge_irr}/>
      <TextField id="replenishment-scenario-transfer_arrival_date" label="تاریخ فرضی رسیدن انتقال (شمسی)" calendar ltr value={arrival} onChange={e=>{setArrival(e.target.value);setResult(undefined);}} error={form.fieldErrors.transfer_arrival_date}/></div>
      <FormMessage>{form.formError}</FormMessage><Button busy={form.busy} disabled={!policy} onClick={()=>void compare()}>محاسبهٔ سناریو‌ها</Button>
    </Panel>
    {result&&<Panel className="space-y-3"><PanelTitle>نتیجهٔ مقایسه</PanelTitle><p className="text-sm text-muted">سیاست نسخهٔ {result.policy_version.toLocaleString('fa-IR')} · تاریخ هدف {formatDate(result.target_date)}</p>
      <ReviewLimits limits={result.coverage_limits}/><Table stickyFirstColumn caption="نتایج مدل‌شدهٔ تأمین"><THead><tr><TH>اقدام</TH><TH>خرید جدید</TH><TH>انتقال ممکن</TH><TH>کسری حداقل</TH><TH>مبلغ فرضی خرید</TH><TH>تغییر مبلغ</TH></tr></THead><tbody>{result.options.map(row=><TR key={row.action}><TD>{reviewLabel(row.action)}</TD><TD>{formatOrderQuantity(row.new_purchase_quantity)}</TD><TD>{formatOrderQuantity(row.candidate_transfer_quantity)}</TD><TD>{row.below_policy_minimum_quantity_at_target_date===null?'نامشخص':formatOrderQuantity(row.below_policy_minimum_quantity_at_target_date)}</TD><TD>{amount(row.modeled_new_spend_irr)}</TD><TD>{amount(row.change_in_new_spend_irr)}</TD></TR>)}</tbody></Table>
      {result.transfers.length>0&&<Table caption="منابع انتقال پیشنهادی"><THead><tr><TH>انبار مبدأ</TH><TH>انبار مقصد</TH><TH>مقدار</TH></tr></THead><tbody>{result.transfers.map((row,index)=><TR key={index}><TD>{warehouse(row.source_warehouse_id)}</TD><TD>{warehouse(row.destination_warehouse_id)}</TD><TD>{formatOrderQuantity(row.quantity)}</TD></TR>)}</tbody></Table>}
      <div className="flex flex-wrap gap-2"><EvidenceLink companyId={id} path={result.planning_path} label="برنامهٔ تأمین"/><EvidenceLink companyId={id} path={result.transfer_path} label="منابع انتقال"/></div><p className="text-xs text-muted wrap-anywhere"><bdi>{result.source_version}</bdi></p>
    </Panel>}
  </>;
}

export function DiscountScenario() {
  const {company,can}=useCompany();const id=company.company_id;
  const [page,setPage]=useState(0);
  const quotes=useResource(`review-quotes:${id}:${page}`,signal=>salesQuotesApi.list(id,page*25,signal));
  const parties=useResource(can('counterparties','view')?`review-quote-parties:${id}`:null,signal=>masterApi.list(id,'counterparty',signal));
  const items=useResource(can('items','view')?`review-items:${id}`:null,signal=>masterApi.list(id,'item',signal));
  const [quoteId,setQuoteId]=useState('');
  const [position,setPosition]=useState('1');
  const [percentages,setPercentages]=useState('۵، ۱۰');
  const [cost,setCost]=useState('');
  const [result,setResult]=useState<DiscountComparison>();
  const form=useFormSubmit('discount-scenario');
  const quote=quotes.data?.find(row=>row.id===quoteId);
  async function compare(){
    const alternatives=percentages.split(/[,،]/).map(value=>parseOrderDecimal(value.trim()));
    const unitCost=cost?parseOrderDecimal(cost):null;
    if(!quote||!alternatives.length||alternatives.length>10||alternatives.some(value=>!value||Number(value)<=0||Number(value)>100)||new Set(alternatives).size!==alternatives.length||(cost&&!unitCost)){
      form.reject({alternatives:'یک تا ده درصد متمایز، بزرگ‌تر از صفر و حداکثر ۱۰۰ وارد کنید.'});return;
    }
    const value=await form.submit(()=>financialReviewApi.discounts(id,{quote_id:quote.id,quote_digest:quote.digest,line_position:Number(position),alternatives:alternatives as string[],estimated_unit_cost_irr:unitCost}));
    if(value)setResult(value);
  }
  return <>
    <Panel className="space-y-3"><PanelTitle>مقایسهٔ تخفیف کنترل‌شده</PanelTitle>
      {quotes.loading?<SkeletonRows/>:quotes.error?<ErrorState message={errorMessage(quotes.error)} action={<Button onClick={quotes.reload}>تلاش مجدد</Button>}/>:<SelectField id="discount-scenario-quote" label="پیشنهاد فروش" required placeholder="انتخاب پیشنهاد" value={quoteId} onChange={e=>{setQuoteId(e.target.value);setPosition('1');setResult(undefined);}} options={(quotes.data??[]).slice(0,25).map(row=>({value:row.id,label:`${parties.data?.find(p=>p.id===row.customer_id)?.name??row.customer_id} · ${formatDate(row.quoted_on)}`}))}/>}
      {quotes.data?.length===0&&<p className="text-sm text-muted">پیشنهاد فروشی برای مقایسه وجود ندارد.</p>}
      {(page>0||(quotes.data?.length??0)>25)&&<div className="flex gap-2"><Button variant="secondary" disabled={!page} onClick={()=>{setPage(page-1);setQuoteId('');setResult(undefined);}}>قبلی</Button><Button variant="secondary" disabled={(quotes.data?.length??0)<=25} onClick={()=>{setPage(page+1);setQuoteId('');setResult(undefined);}}>بعدی</Button></div>}
      {quote&&<SelectField id="discount-scenario-line_position" label="ردیف پیشنهاد" value={position} onChange={e=>{setPosition(e.target.value);setResult(undefined);}} options={quote.lines.map((line,index)=>({value:String(index+1),label:`${items.data?.find(item=>item.id===line.item_id)?.name??line.item_id} · ${amount(line.unit_price_irr)}`}))}/>}
      <TextField id="discount-scenario-alternatives" label="درصد‌های تخفیف فرضی" required hint="درصد‌ها را با ویرگول جدا کنید." value={percentages} onChange={e=>{setPercentages(e.target.value);setResult(undefined);}} error={form.fieldErrors.alternatives}/>
      <AmountField id="discount-scenario-estimated_unit_cost_irr" label="بهای واحد فرضی (ریال)" value={cost} onValueChange={value=>{setCost(value);setResult(undefined);}} error={form.fieldErrors.estimated_unit_cost_irr}/>
      <FormMessage>{form.formError??form.fieldErrors.quote_digest}</FormMessage><Button busy={form.busy} disabled={!quote} onClick={()=>void compare()}>محاسبهٔ سناریو‌ها</Button>
    </Panel>
    {result&&<Panel className="space-y-3"><PanelTitle>نتیجهٔ مقایسهٔ تخفیف</PanelTitle><p className="text-sm text-muted">مقدار ثابت {formatOrderQuantity(result.quantity)}</p><ReviewLimits limits={result.coverage_limits}/>
      <Table caption="اثر فرضی تخفیف بر فروش"><THead><tr><TH>تخفیف</TH><TH>قیمت واحد</TH><TH>درآمد</TH><TH>مبلغ تخفیف</TH><TH>سود ناخالص برآوردی</TH></tr></THead><tbody>{[result.baseline,...result.alternatives].map((row,index)=><TR key={row.discount_percent}><TD>{index===0?'مبنا':`${formatOrderQuantity(row.discount_percent)}٪`}</TD><TD>{amount(row.unit_price_irr)}</TD><TD>{amount(row.revenue_irr)}</TD><TD>{amount(row.discount_amount_irr)}</TD><TD>{amount(row.estimated_gross_margin_irr)}</TD></TR>)}</tbody></Table>
      <EvidenceLink companyId={id} path={result.source_path} label="بازبینی پیشنهاد فروش"/><p className="text-xs text-muted wrap-anywhere"><bdi>{result.source_version}</bdi></p>
    </Panel>}
  </>;
}
