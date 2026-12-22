'use client';

import { SectionTabs } from '@/components/ui/section-tabs';

import { useState } from 'react';
import { FxRateFields } from './fx-rate-fields';
import type { FxRate } from '@/lib/api/fx-rates';
import { useRouter } from 'next/navigation';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { TextField, FormMessage } from '@/components/ui/field';
import { AmountField } from '@/components/ui/amount-field';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows, EmptyState } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import { masterApi } from '@/lib/api/master-data';
import { createServiceInvoice, purchaseInvoicePostingApi, tradeDocumentsApi, type TradeDocumentScope, type ServiceInvoiceInput } from '@/lib/api/trade-documents';
import { errorMessage } from '@/lib/api/messages';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { parseOrderDecimal } from '@/lib/trade-orders';
import { PurchaseInvoicePostingReview } from './purchase-invoice-posting-review';
import { orderIcons } from './order-icons';
import { DocumentStatusBadge } from './document-status-badge';
import { ConfirmDialog, Dialog, DialogPresence } from '@/components/ui/dialog';
import { DocumentReturnsPanel } from './document-returns-panel';
import { SettlementAdjustmentsPanel } from './settlement-adjustments-panel';
import { InvoiceVatPanel } from '@/components/tax/invoice-vat-panel';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';
import { useTradeOrder } from '@/hooks/use-trade-orders';

function emptyLine() { return {key: crypto.randomUUID(), item_id: '', account_id: '', quantity: '1', unit_price_irr: ''}; }

export function ServiceInvoiceEditor() {
  const {company: {company_id: id}, can, access} = useCompany();
  const router = useRouter();
  const path = `/companies/${id}/purchases/services`;
  const [date, setDate] = useState(journalDateInput);
  const [currency,setCurrency]=useState(''), [rate,setRate]=useState<FxRate|null>(null);
  const [due, setDue] = useState('');
  const [supplier, setSupplier] = useState('');
  const [branch, setBranch] = useState('');
  const [reference, setReference] = useState('');
  const [basis, setBasis] = useState('');
  const [vat, setVat] = useState('');
  const [treatment, setTreatment] = useState('none');
  const [lines, setLines] = useState(() => [emptyLine()]);
  const parties = useResource(`service-parties:${id}`, signal=>masterApi.list(id,'counterparty',signal));
  const services = useResource(`service-items:${id}`, signal=>masterApi.list(id,'item',signal));
  const accounts = useResource(`service-accounts:${id}`, signal=>chartApi.accounts(id,{signal}));
  const roles = useResource(`service-roles:${id}`, signal=>chartApi.roles(id,{signal}));
  const branches = useResource(can('branches','view') ? `service-branches:${id}` : null, signal=>accessApi.listBranches(id,{signal}));
  const key = useTradeDraftRequestKey();
  const {busy, fieldErrors, formError, submit, reject} = useFormSubmit('service-invoice');
  const allowedAccounts = (accounts.data??[]).filter(row=>row.is_active && row.level==='subsidiary' && row.normal_balance==='debit' && /^[1278]/.test(row.code) &&
    (!row.detail1?.required || row.detail1.type==='counterparty') && (!row.detail2?.required || row.detail2.type==='counterparty') &&
    !(roles.data??[]).some(role=>role.account_id===row.id && !['prepaid_expense','asset_under_construction'].includes(role.role)));
  const serviceOptions = (services.data??[]).filter(row=>row.is_active && row.is_service).map(row=>({value:row.id,label:`${row.code} · ${row.name}`}));
  function update(key: string, field: keyof Omit<ReturnType<typeof emptyLine>, 'key'>, value: string) {
    setLines(current=>current.map(line=>line.key===key ? {...line,[field]:value} : line));
  }
  async function save() {
    const documentDate = journalDateToIso(date), dueDate = due ? journalDateToIso(due) : null;
    if (!documentDate) return reject({document_date:'تاریخ معتبر وارد کنید.'});
    if (due && !dueDate) return reject({due_date:'تاریخ سررسید معتبر وارد کنید.'});
    if(currency&&!rate)return reject({rate_version:'نسخه نرخ را انتخاب کنید.'});
    if (!supplier) return reject({supplier_id:'تأمین‌کننده را انتخاب کنید.'});
    if (access?.branch_scope==='selected' && !branch) return reject({branch_id:'شعبه را انتخاب کنید.'});
    if (!reference.trim()) return reject({invoice_reference:'مرجع فاکتور را وارد کنید.'});
    if (!basis.trim()) return reject({vat_basis:'مبنای مالیاتی را وارد کنید.'});
    if (treatment!=='none' && (!parseOrderDecimal(vat,Boolean(currency)) || vat==='0')) return reject({[currency?"expected_vat_original":"expected_vat_irr"]:'مبلغ مالیات معتبر وارد کنید.'});
    const entries: ServiceInvoiceInput['lines'] = [];
    for (const [index,line] of lines.entries()) {
      const quantity = parseOrderDecimal(line.quantity), price = parseOrderDecimal(line.unit_price_irr);
      if (!line.item_id) return reject({[`lines.${index}.item_id`]:'خدمت را انتخاب کنید.'});
      if (!line.account_id) return reject({[`lines.${index}.account_id`]:'حساب معین را انتخاب کنید.'});
      if (!quantity || quantity==='0') return reject({[`lines.${index}.quantity`]:'مقدار مثبت وارد کنید.'});
      if (!price || price==='0') return reject({[`lines.${index}.${currency?"unit_price_currency":"unit_price_irr"}`]:'قیمت مثبت وارد کنید.'});
      entries.push({item_id:line.item_id,account_id:line.account_id,quantity,...(currency?{unit_price_currency:price}:{unit_price_irr:price})});
    }
    const body: ServiceInvoiceInput = {document_date:documentDate,branch_id:branch||null,supplier_id:supplier,lines:entries,...(currency&&rate?{currency_code:currency,rate_effective_date:rate.effective_date,rate_version:rate.version,rate_irr:rate.rate_irr,rate_source:rate.source}:{}),review:{version:null,invoice_reference:reference.trim(),due_date:dueDate,vat_basis:basis.trim(),no_vat_confirmed:treatment==='none',...(currency?{expected_vat_original:treatment==='none'?null:parseOrderDecimal(vat,Boolean(currency))}:{expected_vat_irr:treatment==='none'?null:parseOrderDecimal(vat,Boolean(currency))}),recoverable_vat_confirmed:treatment==='recoverable',nonrecoverable_vat_confirmed:treatment==='nonrecoverable'}};
    const result = await submit(()=>createServiceInvoice(id,body,key(body)));
    if (result) router.push(`${path}/${result.order_id}/${result.posting.invoice_id}`);
  }
  const resources = [parties,services,accounts,roles,branches];
  const failure = resources.find(resource=>resource.error);
  return <>
    <PageHeader icon={<orderIcons.purchase size={24}/>} title="فاکتور خرید خدمات جدید" actions={<ButtonLink href={path}>فهرست فاکتورها</ButtonLink>}/>
    {resources.some(resource=>resource.loading) ? <SkeletonRows/> : failure ? <ErrorState message={errorMessage(failure.error)} action={<Button onClick={failure.reload}>تلاش مجدد</Button>}/> : <Panel className="space-y-4">
      <div className="grid gap-3 md:grid-cols-2"><SelectField id="service-invoice-supplier_id" label="تأمین‌کننده" required value={supplier} placeholder="انتخاب" options={(parties.data??[]).filter(row=>row.is_active).map(row=>({value:row.id,label:row.name}))} onChange={event=>setSupplier(event.target.value)} error={fieldErrors.supplier_id}/>
      <SelectField id="service-invoice-branch_id" label="شعبه" value={branch} options={[...(access?.branch_scope==='all'?[{value:'',label:'سطح شرکت'}]:[{value:'',label:'انتخاب'}]),...(branches.data??[]).filter(row=>row.is_active&&(access?.branch_scope==='all'||access?.branch_ids.includes(row.id))).map(row=>({value:row.id,label:row.name}))]} onChange={event=>setBranch(event.target.value)} error={fieldErrors.branch_id}/>
      <TextField id="service-invoice-document_date" label="تاریخ فاکتور" calendar required value={date} onChange={event=>{setDate(event.target.value);setRate(null);}} error={fieldErrors.document_date}/><TextField id="service-invoice-due_date" label="سررسید" calendar value={due} onChange={event=>setDue(event.target.value)} error={fieldErrors.due_date}/><TextField id="service-invoice-invoice_reference" label="مرجع فاکتور فروشنده" value={reference} required onChange={event=>setReference(event.target.value)} error={fieldErrors.invoice_reference}/></div>
      <FxRateFields prefix="service-invoice" rateError={fieldErrors.rate_version} currency={currency} rate={rate} setCurrency={setCurrency} setRate={setRate} date={journalDateToIso(date)}/>
      <PanelTitle>اقلام خدمات</PanelTitle>
      {!serviceOptions.length && <EmptyState title="هنوز خدمتی تعریف نشده است." action={can('items','create')?<ButtonLink href={`/companies/${id}/settings/master-data/item`}>تعریف خدمت</ButtonLink>:undefined}/>}
      {lines.map((line,index)=><div key={line.key} className="grid gap-3 rounded-control border border-border p-3 md:grid-cols-2">
        <SelectField id={`service-invoice-lines.${index}.item_id`} label="خدمت" required value={line.item_id} placeholder="انتخاب" options={serviceOptions} onChange={event=>update(line.key,'item_id',event.target.value)} error={fieldErrors[`lines.${index}.item_id`]}/>
        <SelectField id={`service-invoice-lines.${index}.account_id`} label="حساب معین" required value={line.account_id} placeholder="انتخاب" options={allowedAccounts.map(row=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={event=>update(line.key,'account_id',event.target.value)} error={fieldErrors[`lines.${index}.account_id`]||fieldErrors.service_account_id}/>
        <AmountField id={`service-invoice-lines.${index}.quantity`} label="مقدار" required value={line.quantity} onValueChange={value=>update(line.key,'quantity',value)} error={fieldErrors[`lines.${index}.quantity`]}/>
        <AmountField id={`service-invoice-lines.${index}.${currency?"unit_price_currency":"unit_price_irr"}`} label={`قیمت واحد (${currency||"ریال"})`} required value={line.unit_price_irr} onValueChange={value=>update(line.key,'unit_price_irr',value)} error={fieldErrors[`lines.${index}.unit_price_currency`]||fieldErrors[`lines.${index}.unit_price_irr`]}/>
        {lines.length>1&&<Button variant="ghost" onClick={()=>setLines(current=>current.filter(row=>row.key!==line.key))}>حذف ردیف</Button>}
      </div>)}
      <Button variant="secondary" disabled={lines.length>=100} onClick={()=>setLines(current=>[...current,emptyLine()])}>افزودن ردیف</Button>
      <div className="grid gap-3 md:grid-cols-2"><SelectField id="service-invoice-treatment" label="وضعیت ارزش افزوده" value={treatment} options={[{value:'none',label:'بدون ارزش افزوده'},{value:'recoverable',label:'قابل بازیافت'},{value:'nonrecoverable',label:'غیرقابل بازیافت'}]} onChange={event=>setTreatment(event.target.value)}/>{treatment!=='none'&&<AmountField id={`service-invoice-${currency?"expected_vat_original":"expected_vat_irr"}`} label={`مالیات ارزش افزوده (${currency||"ریال"})`} value={vat} onValueChange={setVat} error={fieldErrors.expected_vat_original||fieldErrors.expected_vat_irr}/>}<TextField id="service-invoice-vat_basis" label="مبنای مالیاتی" required value={basis} onChange={event=>setBasis(event.target.value)} error={fieldErrors.vat_basis}/></div>
      <FormMessage>{formError}</FormMessage><Button busy={busy} onClick={()=>void save()}>آماده‌سازی پیش‌نویس فاکتور</Button>
    </Panel>}
  </>;
}

export function ServiceInvoiceDetail({orderId,invoiceId}:{orderId:string;invoiceId:string}) {
  const {company:{company_id:id},can}=useCompany();
  const router = useRouter();
  const scope: TradeDocumentScope={companyId:id,orderId,kind:'purchase',documentType:'invoice'};
  const document=useResource(`service-document:${id}:${orderId}:${invoiceId}`,signal=>tradeDocumentsApi.get(scope,invoiceId,signal));
  const order=useTradeOrder('purchase',orderId);
  const resource=useResource(can('journals','view')?`service-invoice:${id}:${orderId}:${invoiceId}`:null,signal=>purchaseInvoicePostingApi.get(scope,invoiceId,signal));
  const posting=resource.data;
  const invoice=document.data;
  const [confirm,setConfirm]=useState(false);
  const [withdrawing,setWithdrawing]=useState(false);
  const [reason,setReason]=useState('');
  const {busy,submit,formError}=useFormSubmit('service-post');
  const withdrawal=useFormSubmit('service-withdraw');
  const [revision,setRevision]=useState(0);
  function refresh(){resource.reload();document.reload();setRevision(current=>current+1);}
  async function approve(){if(posting && await submit(()=>purchaseInvoicePostingApi.post(scope,invoiceId,{version:posting.version,digest:posting.digest}))){setConfirm(false);refresh();}}
  async function withdraw(){if(!invoice||!reason.trim())return withdrawal.reject({reason:'علت ابطال را وارد کنید.'});if(await withdrawal.submit(()=>purchaseInvoicePostingApi.withdraw(scope,invoiceId,{version:invoice.version,reason:reason.trim()})))router.push(`/companies/${id}/purchases/services`);}
  return <><PageHeader icon={<orderIcons.purchase size={24}/>} title="فاکتور خرید خدمات"/>
    {document.loading||resource.loading?<SkeletonRows/>:document.error||resource.error?<ErrorState message={errorMessage(document.error??resource.error)} action={<Button onClick={refresh}>تلاش مجدد</Button>}/>:invoice&&invoice.warehouse_id===null?<>
      <SectionTabs label="جزئیات فاکتور خدمات" sections={[
        { value: "lines", label: "اقلام و ثبت حسابداری", content: <Panel className="space-y-4"><DocumentStatusBadge status={invoice.status}/>{invoice.number && <p className="text-sm">شماره سند <bdi dir="ltr">{invoice.number}</bdi></p>}
          {posting?<PurchaseInvoicePostingReview posting={posting} scope={scope} listPage={0} services/>:<Table caption="اقلام خدمات"><THead><tr><TH>خدمت</TH><TH>مقدار</TH><TH>قیمت واحد</TH></tr></THead><tbody>{invoice.lines.map(line=><TR key={line.id}><TD>{line.item_name}</TD><TD>{formatOrderQuantity(line.quantity)} {line.unit}</TD><TD>{line.unit_price_irr?formatOrderAmount(line.unit_price_irr):'—'}</TD></TR>)}</tbody></Table>}
          <div className="flex flex-wrap gap-2">{posting&&invoice.status==='draft'&&can('purchasing','approve')&&can('journals','approve')&&can('journals','post')&&<Button onClick={()=>setConfirm(true)}>تأیید نسخه و ثبت قطعی</Button>}
          {invoice.status==='draft'&&can('purchasing','approve')&&can('journals','view')&&<Button variant="secondary" onClick={()=>setWithdrawing(true)}>ابطال پیش‌نویس</Button>}
          {invoice.status==='posted'&&can('settlements','view')&&can('purchasing','view')&&can('counterparties','view')&&<ButtonLink href={`/companies/${id}/treasury/payables`}>بدهی‌های باز</ButtonLink>}</div>
          </Panel> },
        { value: "tax", label: "مالیات", content: invoice.status!=='withdrawn'&&can('tax','view')&&can('journals','view')&&<InvoiceVatPanel scope={scope} invoice={invoice} revision={revision}/> },
        { value: "returns", label: "برگشت‌ها", content: invoice.status==='posted'&&<DocumentReturnsPanel scope={scope} invoice={invoice} onPosted={refresh}/> },
        { value: "settlements", label: "تسویه‌ها", content: invoice.status==='posted'&&order.data&&can('settlements','view')&&<SettlementAdjustmentsPanel invoiceId={invoiceId} partyId={order.data.counterparty_id} kind="purchase" currency={invoice.currency_code??null} onPosted={refresh}/> }
      ]}/>
    </>:<EmptyState title="پیش‌نویس فاکتور خدمات در دسترس نیست."/>}
    <DialogPresence>{confirm&&posting&&<ConfirmDialog open title="ثبت قطعی فاکتور خدمات" description={<PurchaseInvoicePostingReview posting={posting} scope={scope} listPage={0} services/>} confirmLabel="تأیید و ثبت قطعی" error={formError} busy={busy} onCancel={()=>setConfirm(false)} onConfirm={()=>void approve()}/>}</DialogPresence>
    <DialogPresence>{withdrawing&&<Dialog open title="ابطال پیش‌نویس فاکتور خدمات" onClose={()=>setWithdrawing(false)} footer={<Button busy={withdrawal.busy} onClick={()=>void withdraw()}>تأیید ابطال</Button>}><TextField id="service-withdraw-reason" label="علت ابطال" required value={reason} onChange={event=>setReason(event.target.value)} error={withdrawal.fieldErrors.reason}/><FormMessage>{withdrawal.formError}</FormMessage></Dialog>}</DialogPresence>
  </>;
}
