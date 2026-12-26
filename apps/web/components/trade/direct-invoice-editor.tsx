'use client';

import { useState } from 'react';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { UserRoundedIcon as UserIcon } from '@solar-icons/react/line-duotone/user-rounded';
import { BoxMinimalisticIcon as WarehouseIcon } from '@solar-icons/react/line-duotone/box-minimalistic';
import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { TextField, FormMessage } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { DocumentEntryLayout, DocumentEntryLines } from '@/components/ui/document-entry';
import { InvoiceLine, InvoiceSummary, type InvoiceLayout } from './invoice-entry';
import { ReferenceField } from './reference-field';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { Work } from '@/hooks/use-live-form';
import { useInvoiceCommands } from '@/hooks/use-invoice-commands';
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

export function DirectInvoiceEditor({ kind, onBusy, layout, workspace }: {
  kind: InvoiceType;
  onBusy: (busy: boolean) => void;
  layout: InvoiceLayout;
  workspace?: { copy?: Work['copy']; onSaved: (path: string, version: number) => void; onCancel: () => void };
}) {
  const { can } = useCompany();
  const [mode, setMode] = useState<'new' | 'existing'>('new');
  const draft = useInvoiceDraft(kind, onBusy, workspace);
  const copy = useInvoiceCommands(draft, kind === 'sale', Boolean(workspace), workspace?.copy);
  const fromMovement = !workspace && kind !== 'quote' && can('inventory', 'view') && can(kind === 'sale' ? 'sales' : 'purchasing', 'view');
  const tabs = <>
    {layout.tabs}
    {fromMovement && <ViewTabs label="روش ثبت فاکتور" value={mode} disabled={draft.busy}
      options={[{ value: 'new', label: 'ورود اقلام' }, { value: 'existing', label: kind === 'purchase' ? 'از رسید موجود' : 'از حواله موجود' }]}
      onChange={setMode} />}
  </>;
  if (fromMovement && mode === 'existing') {
    return <DocumentEntryLayout {...layout} tabs={tabs}><ExistingMovementPicker kind={kind} /></DocumentEntryLayout>;
  }
  return <>
    <InvoiceForm kind={kind} draft={draft} layout={{ ...layout, tabs, onCancel: workspace?.onCancel }} />
    {copy}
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
    {order && (
      <div className="flex flex-wrap gap-2">
        {movement?<ButtonLink variant="primary" href={`${paths}/${order}/documents/invoice/new?source_document_id=${encodeURIComponent(movement)}`}>ادامه ثبت فاکتور</ButtonLink>:null}
        <ButtonLink href={`${paths}/${order}/documents/invoice/new`}>فاکتور از سفارش بدون گردش موجود</ButtonLink>
      </div>
    )}
    {orders.error?<ErrorState message={errorMessage(orders.error)} action={<Button onClick={orders.reload}>تلاش مجدد</Button>}/>:orders.loading?<SkeletonRows/>:<>
      <div className="flex items-center justify-between gap-2"><Button variant="secondary" disabled={!orderPage} onClick={()=>{setOrderPage(value=>value-1);setOrder('');setMovement('');}}>قبلی</Button><span>صفحه {toPersianDigits(String(orderPage+1))}</span><Button variant="secondary" disabled={(orders.data?.length??0)<=size} onClick={()=>{setOrderPage(value=>value+1);setOrder('');setMovement('');}}>بعدی</Button></div>
      <SelectField id="direct-invoice-existing-order" label="طرف حساب و سفارش مرتبط" required value={order} placeholder="انتخاب"
        options={(orders.data??[]).slice(0,size).map(row=>({value:row.id,label:`${row.counterparty_name} · ${formatDate(row.order_date)} · ${formatOrderAmount(row.subtotal_irr)} · ${row.id.slice(0,8)}`}))}
        onChange={event=>{setOrder(event.target.value);setMovement('');setMovementPage(0);}}/>
    </>}
    {order?(movements.error?<ErrorState message={errorMessage(movements.error)} action={<Button onClick={movements.reload}>تلاش مجدد</Button>}/>:movements.loading?<SkeletonRows/>:<>
      <div className="flex items-center justify-between gap-2"><Button variant="secondary" disabled={!movementPage} onClick={()=>{setMovementPage(value=>value-1);setMovement('');}}>قبلی</Button><span>صفحه {toPersianDigits(String(movementPage+1))}</span><Button variant="secondary" disabled={(movements.data?.length??0)<=size} onClick={()=>{setMovementPage(value=>value+1);setMovement('');}}>بعدی</Button></div>
      <SelectField id="direct-invoice-existing-movement" label={kind==='purchase'?'رسید خرید':'حواله فروش'} value={movement} required placeholder="انتخاب"
        options={choices.map(row=>({value:row.id,label:`${tradeDocumentReference(row)} · ${row.status==='posted'?'ثبت قطعی':'پیش‌نویس'}`}))} onChange={event=>setMovement(event.target.value)}/>
      {!choices.length?<EmptyState title="گردش قابل تطبیق در این صفحه وجود ندارد."/>:null}
    </>):null}
  </Panel>;
}

function InvoiceForm({ kind, draft, layout }: { kind: InvoiceType; draft: ReturnType<typeof useInvoiceDraft>; layout: InvoiceLayout }) {
  const { company: { company_id: id }, can } = useCompany();
  const { options, warehouses, eligible, fieldErrors, prefix, busy, lines, currency } = draft;
  const quote = kind === 'quote';
  const data = options.data;
  const failure = options.error || warehouses.error;
  if (options.loading || warehouses.loading) return <DocumentEntryLayout {...layout}><SkeletonRows /></DocumentEntryLayout>;
  if (!options.canChooseReferences || (!quote && !can('warehouses', 'view') && !draft.canBuyAssets)) {
    return <DocumentEntryLayout {...layout}>
      <ErrorState message={quote ? 'مجوز مشاهدهٔ طرف حساب، کالا و شعبهٔ الزامی لازم است.' : 'مجوز مشاهدهٔ اطلاعات پایه و انبار لازم است.'} />
    </DocumentEntryLayout>;
  }
  if (failure || !data) return <DocumentEntryLayout {...layout}><ErrorState message={errorMessage(failure)}
    action={<Button onClick={() => { options.reload(); warehouses.reload(); }}>تلاش مجدد</Button>} /></DocumentEntryLayout>;
  if (!data.parties.length || !data.items.length || (options.branchRequired && !data.branches.length)
    || (!quote && !draft.canBuyAssets && !warehouses.data?.length)) {
    return <DocumentEntryLayout {...layout}><EmptyState title="اطلاعات لازم برای ثبت سند آماده نیست." description={[
      !data.parties.length && 'طرف حساب فعالی در دسترس نیست.',
      !data.items.length && 'کالای فعالی در دسترس نیست.',
      options.branchRequired && !data.branches.length && 'شعبهٔ فعالی در دسترس نیست.',
      !quote && !warehouses.data?.length && 'انبار فعالی در دسترس نیست.',
    ].filter(Boolean).join(' ')} action={<ButtonLink href={`/companies/${id}/settings/categories/master_data`}>اطلاعات پایه</ButtonLink>} /></DocumentEntryLayout>;
  }
  const form = {
    id: prefix + '-form', busy, submitLabel: quote ? 'ثبت پیش‌فاکتور' : undefined,
    onSubmit: (event: React.FormEvent) => { event.preventDefault(); if (!busy) void draft.save(); },
  };
  return <DocumentEntryLayout {...layout} form={form}>
    <InvoiceSummary subtotal={draft.subtotal} currency={currency} date={draft.date} prefix={prefix} quote={quote}
      onDate={draft.changeDate} error={fieldErrors.document_date} disabled={busy}>
      <ReferenceField id={prefix + '-counterparty_id'} icon={<UserIcon size={18} />} label={kind === 'purchase' ? 'تأمین‌کننده' : 'مشتری'} required
        value={draft.party} placeholder="انتخاب" kind="counterparty" records={data.parties}
        onChange={event => draft.changeParty(event.target.value)} error={fieldErrors.counterparty_id} disabled={busy} />
      <SelectField id={prefix + '-branch_id'} icon={<BuildingsIcon size={18} />} label="شعبه" required={options.branchRequired} value={draft.branch}
        options={[...(!options.branchRequired ? [{ value: '', label: 'شعبه مرکزی' }] : []), ...data.branches.map(row => ({ value: row.id, label: row.name }))]}
        placeholder="انتخاب" onChange={event => draft.changeBranch(event.target.value)} error={fieldErrors.branch_id} disabled={busy} />
      {quote ? <TextField id={prefix + '-valid_until'} label="اعتبار تا" calendar required value={draft.validUntil}
        onChange={event => draft.setValidUntil(event.target.value)} error={fieldErrors.valid_until} disabled={busy} />
        : <>
          {draft.needsWarehouse && <div className="min-w-0 @min-[42rem]:col-span-2">
            <SelectField id={prefix + '-warehouse_id'} icon={<WarehouseIcon size={18} />} label="انبار" required value={draft.warehouse} placeholder="انتخاب انبار"
              options={eligible.map(row => ({ value: row.id, label: warehouseLabel(warehouses.data ?? [], row.id) }))}
              onChange={event => draft.changeWarehouse(event.target.value)} error={fieldErrors.warehouse_id} disabled={busy}
              hint={!eligible.length ? 'برای این شعبه انبار فعالی در دسترس نیست.' : undefined} />
          </div>}
          <FxRateFields prefix={prefix} rateError={fieldErrors.rate_version} currency={currency} rate={draft.rate}
            setCurrency={draft.changeCurrency} setRate={draft.setRate} date={journalDateToIso(draft.date)}
            inSummary disabled={busy} fixedCurrency={draft.hasAssets && !currency} />
          <FormMessage>{fieldErrors.currency_code}</FormMessage>
        </>}
    </InvoiceSummary>
    <DocumentEntryLines id={prefix + '-lines'} title={`اقلام ${quote ? 'پیش‌فاکتور' : 'فاکتور'} (${toPersianDigits(String(lines.length))})`}
      error={fieldErrors.lines} add={{ label: draft.canBuyAssets ? 'افزودن ردیف' : 'افزودن کالا', disabled: lines.length >= orderLineLimit || busy, onClick: draft.addLine }}>
      {lines.map((line, index) => {
        const field = `lines.${index}`;
        const fieldId = `${prefix}-${field}`;
        return <InvoiceLine key={line.key} prefix={prefix} index={index} item={line.itemId} items={data.items} asset={line.asset}
          quantity={line.quantity} price={line.price} currency={currency} errors={fieldErrors} busy={busy}
          onItem={itemId => draft.update(line.key, { itemId })} onQuantity={quantity => draft.update(line.key, { quantity })}
          onPrice={price => draft.update(line.key, { price })} onRemove={lines.length > 1 ? () => draft.removeLine(line.key) : undefined}
          extra={kind === 'purchase' && <AmountField id={fieldId + '.unit_discount'} label={`تخفیف هر واحد (${currency || 'ریال'})`} value={line.discount}
            onValueChange={discount => draft.update(line.key, { discount })} error={fieldErrors[field + '.unit_discount']} disabled={busy} />}>
          {draft.canBuyAssets && <div className="col-span-full grid gap-3 sm:grid-cols-2">
            <SelectField id={fieldId + '.treatment'} label="نوع ردیف" value={line.asset ? 'asset' : 'stock'}
              options={[{ value: 'stock', label: 'کالای انباری' }, { value: 'asset', label: 'دارایی ثابت' }]}
              disabled={busy} onChange={event => draft.update(line.key, { asset: event.target.value === 'asset' })} />
            {line.asset && <SelectField id={fieldId + '.asset_category_id'} label="گروه دارایی" required
              value={line.category} placeholder="انتخاب گروه" disabled={busy || draft.categories.loading}
              options={(draft.categories.data ?? []).map(row => ({ value: row.id, label: row.name }))}
              error={fieldErrors[field + '.asset_category_id']} onChange={event => draft.update(line.key, { category: event.target.value })}
              hint={draft.categories.data?.length === 0 ? 'ابتدا گروه دارایی را در دفتر دارایی‌ها تعریف کنید.' : undefined} />}
          </div>}
          {quote && line.itemId && <div className="col-span-full">
            <PriceRulePicker key={line.itemId + ':' + draft.party} itemId={line.itemId}
              fieldId={fieldId + '.price_rule_id'} date={draft.date} quantity={line.quantity} branch={draft.branch}
              channel="" contract="" selected={line.priceRuleId}
              onSelect={rule => draft.update(line.key, { price: rule.unit_price_irr, priceRuleId: rule.id })} />
            <FormMessage>{fieldErrors[field + '.price_rule_id']}</FormMessage>
          </div>}
        </InvoiceLine>;
      })}
    </DocumentEntryLines>
    {kind === 'purchase' && <PurchaseVatPreview companyId={id} date={draft.date} foreign={Boolean(currency)} lines={lines} allowed={can('tax', 'view')} />}
    {draft.hasAssets && Boolean(draft.categories.error) && <ErrorState message={errorMessage(draft.categories.error)}
      action={<Button onClick={draft.categories.reload}>تلاش مجدد</Button>} />}
    {kind === 'purchase' && can('inventory', 'create') && (!draft.hasAssets || draft.costs.length > 0) && <InvoiceCostFields rows={draft.costs} onChange={draft.setCosts}
      supplierId={draft.party} documentDate={draft.date} errors={fieldErrors} prefix={prefix} disabled={busy} />}
    <FormMessage>{fieldErrors.costs}</FormMessage>
    <FormMessage>{draft.formError}</FormMessage>
  </DocumentEntryLayout>;
}
