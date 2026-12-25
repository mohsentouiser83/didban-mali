'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { TextField, FormMessage } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { TabContent } from '@/components/ui/section-tabs';
import { ReferenceField } from './reference-field';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useInvoiceDraft } from '@/hooks/use-invoice-draft';
import { useResource } from '@/hooks/use-resource';
import { orderLineLimit } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { warehouseLabel } from '@/lib/api/master-data';
import { tradeDocumentsApi } from '@/lib/api/trade-documents';
import { tradeOrdersApi, type OrderKind } from '@/lib/api/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateToIso } from '@/lib/journal-format';
import { availableMatchQuantity, tradeDocumentReference } from '@/lib/trade-documents';
import type { InvoiceType } from '@/lib/trade-navigation';
import { formatOrderAmount, tradeOrderPath } from '@/lib/trade-orders';
import { FxRateFields } from './fx-rate-fields';
import { InvoiceCostFields } from './invoice-cost-fields';
import { PriceRulePicker } from './price-rule-picker';
import { PurchaseVatPreview } from './purchase-vat-preview';

export function DirectInvoiceEditor({ kind, onBusy }: { kind: InvoiceType; onBusy: (busy: boolean) => void }) {
  const { can } = useCompany();
  const [mode, setMode] = useState<'new' | 'existing'>('new');
  const draft = useInvoiceDraft(kind, onBusy);
  const fromMovement = kind !== 'quote' && can('inventory', 'view') && can(kind === 'sale' ? 'sales' : 'purchasing', 'view');
  return <>
    {fromMovement && <ViewTabs label="روش ثبت فاکتور" value={mode} disabled={draft.busy}
      options={[{ value: 'new', label: 'فاکتور جدید' }, { value: 'existing', label: kind === 'purchase' ? 'از رسید موجود' : 'از حواله موجود' }]}
      onChange={setMode} />}
    <TabContent value={mode}>
      {fromMovement && mode === 'existing' ? <ExistingMovementPicker kind={kind} /> : <InvoiceForm kind={kind} draft={draft} />}
    </TabContent>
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

function InvoiceForm({ kind, draft }: { kind: InvoiceType; draft: ReturnType<typeof useInvoiceDraft> }) {
  const { company: { company_id: id }, can } = useCompany();
  const { options, warehouses, eligible, fieldErrors, prefix, busy, lines, currency } = draft;
  const quote = kind === 'quote';
  const data = options.data;
  const failure = options.error || warehouses.error;
  if (options.loading || warehouses.loading) return <SkeletonRows />;
  if (!options.canChooseReferences || (!quote && !can('warehouses', 'view'))) {
    return <ErrorState message={quote ? 'مجوز مشاهدهٔ طرف حساب، کالا و شعبهٔ الزامی لازم است.' : 'مجوز مشاهدهٔ اطلاعات پایه و انبار لازم است.'} />;
  }
  if (failure || !data) return <ErrorState message={errorMessage(failure)}
    action={<Button onClick={() => { options.reload(); warehouses.reload(); }}>تلاش مجدد</Button>} />;
  if (!data.parties.length || !data.items.length || (options.branchRequired && !data.branches.length) || (!quote && !warehouses.data?.length)) {
    return <EmptyState title="اطلاعات لازم برای ثبت سند آماده نیست." description={[
      !data.parties.length && 'طرف حساب فعالی در دسترس نیست.',
      !data.items.length && 'کالای فعالی در دسترس نیست.',
      options.branchRequired && !data.branches.length && 'شعبهٔ فعالی در دسترس نیست.',
      !quote && !warehouses.data?.length && 'انبار فعالی در دسترس نیست.',
    ].filter(Boolean).join(' ')} action={<ButtonLink href={`/companies/${id}/settings/categories/master_data`}>اطلاعات پایه</ButtonLink>} />;
  }
  const priceField = currency ? 'unit_price_currency' : 'unit_price_irr';
  return <form className="space-y-4" noValidate aria-busy={busy} onSubmit={event => {
    event.preventDefault();
    if (!busy) void draft.save();
  }}>
    <Panel className="grid gap-3 md:grid-cols-2">
      <TextField id={prefix + '-document_date'} label={quote ? 'تاریخ پیش‌فاکتور' : 'تاریخ فاکتور'} calendar required
        value={draft.date} onChange={event => draft.changeDate(event.target.value)} error={fieldErrors.document_date} disabled={busy} />
      {quote && <TextField id={prefix + '-valid_until'} label="اعتبار تا" calendar required value={draft.validUntil}
        onChange={event => draft.setValidUntil(event.target.value)} error={fieldErrors.valid_until} disabled={busy} />}
      <ReferenceField id={prefix + '-counterparty_id'} label={kind === 'purchase' ? 'تأمین‌کننده' : 'مشتری'} required
        value={draft.party} placeholder="انتخاب" kind="counterparty" records={data.parties}
        onChange={event => draft.changeParty(event.target.value)} error={fieldErrors.counterparty_id} disabled={busy} />
      <SelectField id={prefix + '-branch_id'} label="شعبه" required={options.branchRequired} value={draft.branch}
        options={[...(!options.branchRequired ? [{ value: '', label: 'شعبه مرکزی' }] : []), ...data.branches.map(row => ({ value: row.id, label: row.name }))]}
        placeholder="انتخاب" onChange={event => draft.changeBranch(event.target.value)} error={fieldErrors.branch_id} disabled={busy} />
      {!quote && <>
        <SelectField id={prefix + '-warehouse_id'} label="انبار" required value={draft.warehouse} placeholder="انتخاب"
          options={eligible.map(row => ({ value: row.id, label: warehouseLabel(warehouses.data ?? [], row.id) }))}
          onChange={event => draft.changeWarehouse(event.target.value)} error={fieldErrors.warehouse_id} disabled={busy} />
        <FxRateFields prefix={prefix} rateError={fieldErrors.rate_version} currency={currency} rate={draft.rate}
          setCurrency={draft.changeCurrency} setRate={draft.setRate} date={journalDateToIso(draft.date)} />
      </>}
    </Panel>
    <Panel className="space-y-3">
      <PanelTitle actions={<Button type="button" variant="secondary" disabled={lines.length >= orderLineLimit || busy}
        onClick={draft.addLine}>افزودن کالا</Button>}>{quote ? 'اقلام پیش‌فاکتور' : 'اقلام فاکتور'}</PanelTitle>
      {lines.map((line, index) => {
        const field = `lines.${index}`;
        const fieldId = `${prefix}-${field}`;
        return <div key={line.key} className="grid gap-3 rounded-control border border-border p-3 md:grid-cols-2">
          <ReferenceField id={fieldId + '.item_id'} label="کالا" required value={line.itemId} placeholder="انتخاب" kind="item" records={data.items}
            onChange={event => draft.update(line.key, { itemId: event.target.value })} error={fieldErrors[field + '.item_id']} disabled={busy} />
          <AmountField id={fieldId + '.quantity'} label="مقدار" required value={line.quantity} disabled={busy}
            onValueChange={value => draft.update(line.key, { quantity: value })} error={fieldErrors[field + '.quantity']} />
          <AmountField id={fieldId + '.' + priceField} label={`قیمت واحد (${currency || 'ریال'})`} required value={line.price} disabled={busy}
            onValueChange={value => draft.update(line.key, { price: value })} error={fieldErrors[field + '.' + priceField] || fieldErrors[field + '.unit_price_irr']} />
          {kind === 'purchase' && <AmountField id={fieldId + '.unit_discount'} label={`تخفیف هر واحد (${currency || 'ریال'})`} value={line.discount}
            onValueChange={value => draft.update(line.key, { discount: value })} error={fieldErrors[field + '.unit_discount']} disabled={busy} />}
          {quote && line.itemId && <div className="md:col-span-2">
            <PriceRulePicker key={line.itemId + ':' + draft.party} itemId={line.itemId} defaultGroup={draft.defaultGroup}
              fieldId={fieldId + '.price_rule_id'} date={draft.date} quantity={line.quantity} branch={draft.branch}
              channel="" contract="" selected={line.priceRuleId}
              onSelect={rule => draft.update(line.key, { price: rule.unit_price_irr, priceRuleId: rule.id })} />
            <FormMessage>{fieldErrors[field + '.price_rule_id']}</FormMessage>
          </div>}
          {lines.length > 1 && <Button type="button" variant="ghost" disabled={busy} onClick={() => draft.removeLine(line.key)}>حذف ردیف</Button>}
        </div>;
      })}
      {draft.subtotal !== null && <p>جمع پیش‌فاکتور <bdi>{formatOrderAmount(draft.subtotal)}</bdi></p>}
    </Panel>
    {kind === 'purchase' && <PurchaseVatPreview companyId={id} date={draft.date} foreign={Boolean(currency)} lines={lines} allowed={can('tax', 'view')} />}
    {kind === 'purchase' && can('inventory', 'create') && <InvoiceCostFields rows={draft.costs} onChange={draft.setCosts}
      documentDate={draft.date} errors={fieldErrors} prefix={prefix} disabled={busy} />}
    <FormMessage>{draft.formError}</FormMessage>
    <div className="flex justify-end">
      <Button type="submit" busy={busy}>{quote ? 'ثبت پیش‌فاکتور' : 'ذخیره پیش‌نویس فاکتور'}</Button>
    </div>
  </form>;
}
