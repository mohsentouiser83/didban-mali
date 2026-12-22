'use client';

import { TabContent } from '@/components/ui/section-tabs';

import {useState} from 'react';
import {useRouter} from 'next/navigation';
import {Button,ButtonLink} from '@/components/ui/button';
import {PageHeader} from '@/components/ui/page-header';
import {Panel,PanelTitle} from '@/components/ui/panel';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import {TextField,FormMessage} from '@/components/ui/field';
import {AmountField} from '@/components/ui/amount-field';
import {EmptyState,ErrorState,SkeletonRows} from '@/components/ui/states';
import {useCompany} from '@/components/workspace/company-access-provider';
import {useResource} from '@/hooks/use-resource';
import {useFormSubmit,type FieldErrors} from '@/hooks/use-form-submit';
import {useTradeDraftRequestKey,useTradeOrderOptions} from '@/hooks/use-trade-orders';
import {useTradeDocumentWarehouses} from '@/hooks/use-trade-documents';
import {tradeOrdersApi,type OrderKind} from '@/lib/api/trade-orders';
import {createDirectInvoice,tradeDocumentsApi,type DirectInvoiceInput} from '@/lib/api/trade-documents';
import type {FxRate} from '@/lib/api/fx-rates';
import {warehouseLabel} from '@/lib/api/master-data';
import {journalDateInput,journalDateToIso} from '@/lib/journal-format';
import {availableMatchQuantity,invoiceCosts,type InvoiceCostDraft,tradeDocumentReference} from '@/lib/trade-documents';
import {formatDate, toPersianDigits} from '@/lib/format';
import {formatOrderAmount,parseOrderDecimal,tradeOrderPath} from '@/lib/trade-orders';
import {errorMessage} from '@/lib/api/messages';
import {FxRateFields} from './fx-rate-fields';
import {InvoiceCostFields} from './invoice-cost-fields';
import {orderIcons} from './order-icons';

type Line={key:string;itemId:string;quantity:string;price:string};
const newLine=():Line=>({key:crypto.randomUUID(),itemId:'',quantity:'1',price:''});

export function DirectInvoiceEditor({kind}:{kind:OrderKind}){
  const {company:{company_id:id},can}=useCompany();
  const [mode,setMode]=useState<'new'|'existing'>('new');
  const label=kind==='purchase'?'خرید کالا':'فروش';
  const base=tradeOrderPath(id,kind);
  const Icon=orderIcons[kind];
  return <>
    <PageHeader icon={<Icon size={24}/>} title={`فاکتور ${label} جدید`} actions={<ButtonLink href={`${base}/invoices`}>فهرست فاکتورها</ButtonLink>}/>
    <ViewTabs label="روش ثبت فاکتور" value={mode} options={[{value:'new',label:'فاکتور جدید'},...(can('inventory','view')?[{value:'existing' as const,label:kind==='purchase'?'از رسید موجود':'از حواله موجود'}]:[])]} onChange={setMode}/>
    <TabContent value={mode}>{mode==='existing'?<ExistingMovementPicker kind={kind}/>:<NewInvoiceForm kind={kind}/>}</TabContent>
  </>;
}

function ExistingMovementPicker({kind}:{kind:OrderKind}){
  const {company:{company_id:id}}=useCompany();
  const [order,setOrder]=useState(''),[movement,setMovement]=useState('');
  const [orderPage,setOrderPage]=useState(0),[movementPage,setMovementPage]=useState(0);
  const size=50;
  const orders=useResource(`direct-invoice-orders:${id}:${kind}:${orderPage}`,signal=>tradeOrdersApi.list(id,kind,size+1,orderPage*size,signal));
  const movements=useResource(order?`direct-invoice-movements:${id}:${kind}:${order}:${movementPage}`:null,signal=>tradeDocumentsApi.list({companyId:id,kind,orderId:order,documentType:'movement'},size+1,movementPage*size,signal));
  const paths=tradeOrderPath(id,kind);
  const choices=(movements.data??[]).slice(0,size).filter(row=>row.status!=='withdrawn'&&row.lines.some(line=>Boolean(availableMatchQuantity(line))));
  return <Panel className="space-y-4">
    {orders.error?<ErrorState message={errorMessage(orders.error)} action={<Button onClick={orders.reload}>تلاش مجدد</Button>}/>:orders.loading?<SkeletonRows/>:<>
      <SelectField id="direct-invoice-existing-order" label="طرف حساب و سفارش مرتبط" required value={order} placeholder="انتخاب"
        options={(orders.data??[]).slice(0,size).map(row=>({value:row.id,label:`${row.counterparty_name} · ${formatDate(row.order_date)} · ${formatOrderAmount(row.subtotal_irr)} · ${row.id.slice(0,8)}`}))}
        onChange={event=>{setOrder(event.target.value);setMovement('');setMovementPage(0);}}/>
      <div className="flex items-center justify-between gap-2"><Button variant="secondary" disabled={!orderPage} onClick={()=>{setOrderPage(value=>value-1);setOrder('');setMovement('');}}>قبلی</Button><span>صفحه {toPersianDigits(String(orderPage+1))}</span><Button variant="secondary" disabled={(orders.data?.length??0)<=size} onClick={()=>{setOrderPage(value=>value+1);setOrder('');setMovement('');}}>بعدی</Button></div>
    </>}
    {order?(movements.error?<ErrorState message={errorMessage(movements.error)} action={<Button onClick={movements.reload}>تلاش مجدد</Button>}/>:movements.loading?<SkeletonRows/>:<>
      <SelectField id="direct-invoice-existing-movement" label={kind==='purchase'?'رسید خرید':'حواله فروش'} value={movement} required placeholder="انتخاب"
        options={choices.map(row=>({value:row.id,label:`${tradeDocumentReference(row)} · ${row.status==='posted'?'ثبت قطعی':'پیش‌نویس'}`}))} onChange={event=>setMovement(event.target.value)}/>
      {!choices.length?<EmptyState title="گردش قابل تطبیق در این صفحه وجود ندارد."/>:null}
      <div className="flex items-center justify-between gap-2"><Button variant="secondary" disabled={!movementPage} onClick={()=>{setMovementPage(value=>value-1);setMovement('');}}>قبلی</Button><span>صفحه {toPersianDigits(String(movementPage+1))}</span><Button variant="secondary" disabled={(movements.data?.length??0)<=size} onClick={()=>{setMovementPage(value=>value+1);setMovement('');}}>بعدی</Button></div>
      <div className="flex flex-wrap gap-2">
        {movement?<ButtonLink variant="primary" href={`${paths}/${order}/documents/invoice/new?source_document_id=${encodeURIComponent(movement)}`}>ادامه ثبت فاکتور</ButtonLink>:null}
        <ButtonLink href={`${paths}/${order}/documents/invoice/new`}>فاکتور از سفارش بدون گردش موجود</ButtonLink>
      </div>
    </>):null}
  </Panel>;
}

function NewInvoiceForm({kind}:{kind:OrderKind}){
  const {company:{company_id:id},can}=useCompany();
  const router=useRouter();
  const options=useTradeOrderOptions();
  const warehouses=useTradeDocumentWarehouses(id);
  const [date,setDate]=useState(journalDateInput),[party,setParty]=useState(''),[branch,setBranch]=useState(''),[warehouse,setWarehouse]=useState('');
  const [currency,setCurrency]=useState(''),[rate,setRate]=useState<FxRate|null>(null);
  const [lines,setLines]=useState<Line[]>(()=>[newLine()]);
  const [costs,setCosts]=useState<InvoiceCostDraft[]>([]);
  const requestKey=useTradeDraftRequestKey();
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('direct-invoice');
  const path=tradeOrderPath(id,kind);
  const eligible=(warehouses.data??[]).filter(row=>!row.branch_id||!branch||row.branch_id===branch);
  const data=options.data;

  function update(key:string,value:Partial<Line>){setLines(current=>current.map(line=>line.key===key?{...line,...value}:line));}
  async function save(){
    const errors:FieldErrors={};
    const iso=journalDateToIso(date);
    if(!iso)errors.document_date='تاریخ فاکتور معتبر وارد کنید.';
    if(!party)errors.counterparty_id='طرف حساب را انتخاب کنید.';
    if(options.branchRequired&&!branch)errors.branch_id='شعبه را انتخاب کنید.';
    if(!warehouse)errors.warehouse_id='انبار را انتخاب کنید.';
    if(currency&&(!rate||rate.currency_code!==currency))errors.rate_version='نسخه نرخ را انتخاب کنید.';
    const entries=lines.map((line,index)=>{
      const quantity=parseOrderDecimal(line.quantity),price=parseOrderDecimal(line.price);
      const prefix=`lines.${index}`;
      if(!line.itemId)errors[`${prefix}.item_id`]='کالا را انتخاب کنید.';
      if(!quantity||quantity==='0')errors[`${prefix}.quantity`]='مقدار مثبت وارد کنید.';
      if(price===null)errors[`${prefix}.${currency?'unit_price_currency':'unit_price_irr'}`]='قیمت معتبر وارد کنید.';
      return {item_id:line.itemId,quantity:quantity??'',...(currency?{unit_price_currency:price}:{unit_price_irr:price})};
    });
    const normalizedCosts=invoiceCosts(costs,errors);
    if(Object.keys(errors).length||!iso)return reject(errors);
    const body:DirectInvoiceInput={document_date:iso,branch_id:branch||null,counterparty_id:party,warehouse_id:warehouse,lines:entries,
      ...(currency&&rate?{currency_code:currency,rate_effective_date:rate.effective_date,rate_version:rate.version,rate_irr:rate.rate_irr,rate_source:rate.source}:{}),
      ...(normalizedCosts.length?{costs:normalizedCosts}:{})};
    const result=await submit(()=>createDirectInvoice(id,kind,body,requestKey(body)));
    if(result)router.push(`${path}/${result.order_id}/documents/invoice/${result.invoice.id}`);
  }
  if(options.loading||warehouses.loading)return <SkeletonRows/>;
  if(!options.canChooseReferences||options.error||warehouses.error||!data)return <ErrorState message={options.error||warehouses.error?errorMessage(options.error??warehouses.error):'دسترسی مشاهده اطلاعات پایه و انبار لازم است.'} action={<Button onClick={()=>{options.reload();warehouses.reload();}}>تلاش مجدد</Button>}/>;
  if(!data.parties.length||!data.items.length||!warehouses.data?.length)return <EmptyState title="اطلاعات لازم برای ثبت فاکتور آماده نیست." action={<ButtonLink href={`/companies/${id}/settings/categories/master_data`}>اطلاعات پایه</ButtonLink>}/>;
  return <form className="space-y-4" noValidate onSubmit={event=>{event.preventDefault();void save();}}>
    <Panel className="grid gap-3 md:grid-cols-2">
      <TextField id="direct-invoice-document_date" label="تاریخ فاکتور" calendar required value={date} onChange={event=>{setDate(event.target.value);setRate(null);}} error={fieldErrors.document_date}/>
      <SelectField id="direct-invoice-counterparty_id" label={kind==='purchase'?'تأمین‌کننده':'مشتری'} required value={party} placeholder="انتخاب" options={data.parties.map(row=>({value:row.id,label:row.name+' · '+row.code}))} onChange={event=>setParty(event.target.value)} error={fieldErrors.counterparty_id}/>
      <SelectField id="direct-invoice-branch_id" label="شعبه" required={options.branchRequired} value={branch} options={[...(!options.branchRequired?[{value:'',label:'سطح شرکت'}]:[]),...data.branches.map(row=>({value:row.id,label:row.name}))]} placeholder="انتخاب" onChange={event=>{setBranch(event.target.value);setWarehouse('');}} error={fieldErrors.branch_id}/>
      <SelectField id="direct-invoice-warehouse_id" label="انبار" required value={warehouse} placeholder="انتخاب" options={eligible.map(row=>({value:row.id,label:warehouseLabel(warehouses.data??[],row.id)}))} onChange={event=>{setWarehouse(event.target.value);const selected=eligible.find(row=>row.id===event.target.value);if(selected?.branch_id&&!branch)setBranch(selected.branch_id);}} error={fieldErrors.warehouse_id}/>
      <div className="md:col-span-2"><FxRateFields prefix="direct-invoice" rateError={fieldErrors.rate_version} currency={currency} rate={rate} setCurrency={value=>{setCurrency(value);setLines(current=>current.map(line=>({...line,price:''})));}} setRate={setRate} date={journalDateToIso(date)}/></div>
    </Panel>
    <Panel className="space-y-3">
      <PanelTitle>اقلام فاکتور</PanelTitle>
      {lines.map((line,index)=>{
        const field=`lines.${index}`,fieldId=`direct-invoice-${field}`,priceField=currency?'unit_price_currency':'unit_price_irr';
        return <div key={line.key} className="grid gap-3 rounded-control border border-border p-3 md:grid-cols-2">
          <SelectField id={`${fieldId}.item_id`} label="کالا" required value={line.itemId} placeholder="انتخاب" options={data.items.filter(row=>!row.is_service).map(row=>({value:row.id,label:`${row.name} · ${row.code} · ${row.unit??''}`}))} onChange={event=>update(line.key,{itemId:event.target.value})} error={fieldErrors[`${field}.item_id`]}/>
          <AmountField id={`${fieldId}.quantity`} label="مقدار" required value={line.quantity} onValueChange={value=>update(line.key,{quantity:value})} error={fieldErrors[`${field}.quantity`]}/>
          <AmountField id={`${fieldId}.${priceField}`} label={`قیمت واحد (${currency||'ریال'})`} required value={line.price} onValueChange={value=>update(line.key,{price:value})} error={fieldErrors[`${field}.${priceField}`]||fieldErrors[`${field}.unit_price_irr`]}/>
          {lines.length>1?<Button type="button" variant="ghost" onClick={()=>setLines(current=>current.filter(row=>row.key!==line.key))}>حذف ردیف</Button>:null}
        </div>;
      })}
      <Button type="button" variant="secondary" disabled={lines.length>=100||busy} onClick={()=>setLines(current=>[...current,newLine()])}>افزودن کالا</Button>
    </Panel>
    {kind==='purchase'&&can('inventory','create')?<InvoiceCostFields rows={costs} onChange={setCosts} documentDate={date} errors={fieldErrors} prefix="direct-invoice" disabled={busy}/>:null}
    <FormMessage>{formError}</FormMessage>
    <Button type="submit" busy={busy}>ذخیره پیش‌نویس فاکتور</Button>
  </form>;
}
