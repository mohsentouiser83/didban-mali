import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { BoxIcon as PackageIcon } from '@solar-icons/react/line-duotone/box';
import { TrashBinTrashIcon as TrashIcon } from '@solar-icons/react/linear/trash-bin-trash';
import { useId, useState, type ReactNode } from 'react';
import { AltArrowUpIcon } from '@solar-icons/react/linear/alt-arrow-up';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { Panel } from '@/components/ui/panel';
import { MetricValue } from '@/components/ui/metric-card';
import { DocumentEntryFields, DocumentEntryRow } from '@/components/ui/document-entry';
import { TextField } from '@/components/ui/field';
import type { FieldErrors } from '@/hooks/use-form-submit';
import type { ReferenceOption } from '@/lib/api/master-data';
import { cn } from '@/lib/cn';
import { toPersianDigits } from '@/lib/format';
import { formatJournalAmount, sumRialAmounts } from '@/lib/journal-format';
import { orderDraftSubtotal } from '@/lib/trade-orders';
import type { InvoiceCostDraft } from '@/lib/trade-documents';
import { ReferenceField } from './reference-field';

export type InvoiceLayout = { title: string; icon: ReactNode; back?: string; onCancel?: () => void; tabs: ReactNode };

export function InvoiceSummary({ date, prefix, onDate, error, disabled, quote, children }: {
  date: string;
  prefix: string;
  onDate: (date: string) => void;
  error?: string;
  disabled: boolean;
  quote?: boolean;
  children: ReactNode;
}) {
  return (
    <Panel aria-label="مشخصات فاکتور" className="@container">
      <DocumentEntryFields className="gap-3 @min-[42rem]:grid-cols-[10.5rem_minmax(0,2fr)_minmax(0,1fr)]">
        <TextField id={prefix + '-document_date'} label={quote ? 'تاریخ پیش‌فاکتور' : 'تاریخ فاکتور'}
          icon={<CalendarBlankIcon size={18} />} calendar required
          value={date} onChange={event => onDate(event.target.value)} error={error} disabled={disabled} />
        {children}
      </DocumentEntryFields>
    </Panel>
  );
}

export function InvoiceTotals({ subtotal, currency, vat, costs, quote, children }: {
  subtotal: string | null;
  currency: string;
  vat?: string | null;
  costs?: InvoiceCostDraft[];
  quote?: boolean;
  children?: ReactNode;
}) {
  const [expanded, setExpanded] = useState(false);
  const detailsId = useId();
  const unit = currency || 'ریال';
  const expenses = costs?.every(row => /^\d{1,24}$/.test(row.amount) && BigInt(row.amount) > 0n)
    ? sumRialAmounts(costs.map(row => row.amount)) : null;
  const total = subtotal !== null && vat != null ? sumRialAmounts([subtotal, vat]) : null;
  const result = total ?? subtotal;
  const label = quote ? 'جمع پیش‌فاکتور' : total !== null ? 'مبلغ فاکتور' : 'جمع اقلام';
  const hasDetails = vat !== undefined || Boolean(costs || children);
  const amount = (value: string | null) => value === null ? 'نامشخص' : `${formatJournalAmount(value, 'IRR')} ${unit}`;
  return <div className="min-w-0" aria-live="polite">
    {hasDetails && <div id={detailsId} className={cn('mb-3 space-y-3 md:block', !expanded && 'hidden')}>
      <dl className="space-y-3">
        {total !== null && <div className="flex flex-wrap justify-between gap-1">
          <dt className="text-muted">جمع اقلام</dt><dd className="font-medium wrap-anywhere">{amount(subtotal)}</dd>
        </div>}
        {vat !== undefined && <div className="flex flex-wrap justify-between gap-1">
          <dt className="text-muted">ارزش افزوده</dt><dd className="font-medium wrap-anywhere">{amount(vat)}</dd>
        </div>}
        {costs && <div className="flex flex-wrap justify-between gap-1">
          <dt className="text-muted">هزینه‌های جداگانه</dt>
          <dd className="font-medium wrap-anywhere">{expenses === null ? 'نامشخص' : `${formatJournalAmount(expenses, 'IRR')} ریال`}</dd>
        </div>}
      </dl>
      {children}
    </div>}
    <div className={cn('flex min-w-0 items-center gap-1', hasDetails && 'md:border-t md:border-border md:pt-3')}>
      <div className="min-w-0 flex-1">
        <p className="text-xs text-muted md:text-sm">{label}</p>
        <MetricValue value={amount(result)} className="text-sm font-semibold text-primary tabular-nums wrap-anywhere md:text-xl">
          {amount(result)}
        </MetricValue>
      </div>
      {!quote && hasDetails && <Button variant="ghost" className="px-0 md:hidden" aria-label="جزئیات مبلغ"
        aria-controls={detailsId} aria-expanded={expanded} onClick={() => setExpanded(!expanded)}
        icon={<AltArrowUpIcon size={16} className={cn('motion-safe:transition-transform motion-control', expanded && 'rotate-180')} />} />}
    </div>
  </div>;
}

export function InvoiceLineTotal({ quantity, price, discount, currency }: {
  quantity: string; price: string; discount?: string; currency: string;
}) {
  const amount = orderDraftSubtotal([{ quantity, unit_price_irr: price, unit_discount: discount }]);
  return <div className="min-w-0 text-sm">
    <span className="text-muted">جمع ردیف</span>
    <MetricValue value={amount ?? ''} className="mt-2 font-medium tabular-nums wrap-anywhere">
      {amount === null ? '—' : `${formatJournalAmount(amount, 'IRR')} ${currency || 'ریال'}`}
    </MetricValue>
  </div>;
}

export function InvoiceLine({ prefix, index, item, items, quantity, price, currency, errors, busy, service, asset, discount, treatment,
  onItem, onQuantity, onPrice, onRemove, extra, children }: {
  prefix: string;
  index: number;
  item: string;
  items: ReferenceOption[];
  quantity: string;
  price: string;
  currency: string;
  errors: FieldErrors;
  busy: boolean;
  service?: boolean;
  asset?: boolean;
  discount?: string;
  treatment?: ReactNode;
  onItem: (id: string) => void;
  onQuantity: (value: string) => void;
  onPrice: (value: string) => void;
  onRemove?: () => void;
  extra?: ReactNode;
  children?: ReactNode;
}) {
  const number = toPersianDigits(String(index + 1));
  const field = `lines.${index}`;
  const id = `${prefix}-${field}`;
  const priceField = currency ? 'unit_price_currency' : 'unit_price_irr';
  const unit = items.find(row => row.id === item)?.unit;
  return (
    <DocumentEntryRow label={`ردیف ${number}`} className={cn(
      'items-start gap-y-3 @min-[38rem]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1.2fr)_2.75rem]',
    )}>
      <div className="col-span-full min-w-0 @min-[38rem]:col-span-1">
        <ReferenceField id={id + '.item_id'} label={`${service ? 'خدمت' : asset ? 'دارایی' : 'کالا'} · ${number}`}
          icon={<PackageIcon size={18} />} required value={item} placeholder="انتخاب"
          kind={service ? 'service' : 'item'} records={items} onChange={event => onItem(event.target.value)}
          error={errors[field + '.item_id']} disabled={busy} />
      </div>
      <AmountField id={id + '.quantity'} label={asset ? 'تعداد' : unit ? `مقدار (${unit})` : 'مقدار'}
        required value={quantity} disabled={busy} onValueChange={onQuantity} error={errors[field + '.quantity']} />
      <AmountField id={id + '.' + priceField} label={`قیمت واحد (${currency || 'ریال'})`} required
        value={price} disabled={busy} onValueChange={onPrice}
        error={errors[field + '.' + priceField] || errors[field + '.unit_price_irr']} />
      <InvoiceLineTotal quantity={quantity} price={price} discount={discount} currency={currency} />
      {onRemove && <Button variant="ghost" className="self-end justify-self-end px-0 text-danger"
        icon={<TrashIcon size={17} aria-hidden />} aria-label={`حذف ردیف ${number}`} disabled={busy} onClick={onRemove} />}
      {(treatment || extra || children) && <div className="col-span-full grid min-w-0 gap-3 sm:grid-cols-2">
        {treatment}
        {extra}
        {children}
      </div>}
    </DocumentEntryRow>
  );
}
