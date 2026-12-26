'use client';

import { useCallback, useLayoutEffect, useState } from 'react';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { UserRoundedIcon as UserIcon } from '@solar-icons/react/line-duotone/user-rounded';
import { BoxMinimalisticIcon as WarehouseIcon } from '@solar-icons/react/line-duotone/box-minimalistic';
import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { TextField, FormMessage } from '@/components/ui/field';
import { LinkedInvoice } from './linked-invoice';
import { DocumentEntryLayout, DocumentEntryLines } from '@/components/ui/document-entry';
import { InvoiceLine, InvoiceSummary, InvoiceTotals, type InvoiceLayout } from './invoice-entry';
import { ReferenceField } from './reference-field';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { Work } from '@/hooks/use-live-form';
import { useInvoiceCommands } from '@/hooks/use-invoice-commands';
import { useInvoiceDraft } from '@/hooks/use-invoice-draft';
import { orderLineLimit } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { warehouseLabel } from '@/lib/api/master-data';
import { toPersianDigits } from '@/lib/format';
import { journalDateToIso } from '@/lib/journal-format';
import type { InvoiceType } from '@/lib/trade-navigation';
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
  const [linkedBusy, setLinkedBusy] = useState(false);
  const onLinkedBusy = useCallback((busy: boolean) => {
    setLinkedBusy(busy);
    onBusy(busy);
  }, [onBusy]);
  const [mode, setMode] = useState<'new' | 'existing'>('new');
  const [visitedSource, setVisitedSource] = useState(false);
  const draft = useInvoiceDraft(kind, onBusy, workspace);
  const copy = useInvoiceCommands(draft, kind === 'sale', Boolean(workspace), workspace?.copy);
  const fromMovement = !workspace && kind !== 'quote' && can('inventory', 'view') && can('warehouses', 'view')
    && can('counterparties', 'view') && can(kind === 'sale' ? 'sales' : 'purchasing', 'view');
  const linked = fromMovement && mode === 'existing';
  useLayoutEffect(() => {
    if (visitedSource) document.getElementById(draft.prefix + '-method')?.focus({ preventScroll: true });
  }, [draft.prefix, linked, visitedSource]);
  const tabs = (layout.tabs || fromMovement) && <div className="grid gap-3 sm:grid-cols-2">
    {layout.tabs}
    {fromMovement && <SelectField id={draft.prefix + '-method'} label="روش ورود اقلام" value={mode}
      disabled={draft.busy || linkedBusy} options={[
        { value: 'new', label: 'ورود دستی' },
        { value: 'existing', label: kind === 'purchase' ? 'از رسید موجود' : 'از حواله موجود' },
      ]} onChange={event => {
        setVisitedSource(true);
        setMode(event.target.value === 'existing' ? 'existing' : 'new');
      }} />}
  </div>;
  return <>
    <div hidden={linked}>
      <InvoiceForm kind={kind} draft={draft} layout={{ ...layout, tabs: linked ? null : tabs, onCancel: workspace?.onCancel }} />
      {copy}
    </div>
    {fromMovement && visitedSource && <div hidden={!linked}>
      <LinkedInvoice kind={kind} layout={{ ...layout, tabs: linked ? tabs : null }} initialParty={draft.party}
        onBusy={onLinkedBusy} busy={linkedBusy} />
    </div>}
  </>;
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
  const summary = kind === 'purchase'
    ? <PurchaseVatPreview companyId={id} date={draft.date} lines={lines} currency={currency}
        allowed={can('tax', 'view')} subtotal={draft.subtotal} costs={draft.costs} />
    : <InvoiceTotals subtotal={draft.subtotal} currency={currency} quote={quote}>
        {!quote && <p className="text-xs text-muted">مالیات و مبلغ نهایی در بررسی فاکتور مشخص می‌شود.</p>}
      </InvoiceTotals>;
  return <DocumentEntryLayout {...layout} form={form} summary={summary}>
    <InvoiceSummary date={draft.date} prefix={prefix} quote={quote}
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
          discount={line.discount}
          treatment={draft.canBuyAssets && <SelectField id={fieldId + '.treatment'} label="نوع ردیف" value={line.asset ? 'asset' : 'stock'}
            options={[{ value: 'stock', label: 'کالای انباری' }, { value: 'asset', label: 'دارایی ثابت' }]}
            disabled={busy} onChange={event => draft.update(line.key, { asset: event.target.value === 'asset' })} />}
          extra={kind === 'purchase' && <AmountField id={fieldId + '.unit_discount'} label={`تخفیف هر واحد (${currency || 'ریال'})`} value={line.discount}
            onValueChange={discount => draft.update(line.key, { discount })} error={fieldErrors[field + '.unit_discount']} disabled={busy} />}>
          {line.asset && <SelectField id={fieldId + '.asset_category_id'} label="گروه دارایی" required
            value={line.category} placeholder="انتخاب گروه" disabled={busy || draft.categories.loading}
            options={(draft.categories.data ?? []).map(row => ({ value: row.id, label: row.name }))}
            error={fieldErrors[field + '.asset_category_id']} onChange={event => draft.update(line.key, { category: event.target.value })}
            hint={draft.categories.data?.length === 0 ? 'ابتدا گروه دارایی را در دفتر دارایی‌ها تعریف کنید.' : undefined} />}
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
    {draft.hasAssets && Boolean(draft.categories.error) && <ErrorState message={errorMessage(draft.categories.error)}
      action={<Button onClick={draft.categories.reload}>تلاش مجدد</Button>} />}
    {kind === 'purchase' && can('inventory', 'create') && (!draft.hasAssets || draft.costs.length > 0) && <InvoiceCostFields rows={draft.costs} onChange={draft.setCosts}
      supplierId={draft.party} documentDate={draft.date} errors={fieldErrors} prefix={prefix} disabled={busy} />}
    <FormMessage>{fieldErrors.costs}</FormMessage>
    <FormMessage>{draft.formError}</FormMessage>
  </DocumentEntryLayout>;
}
