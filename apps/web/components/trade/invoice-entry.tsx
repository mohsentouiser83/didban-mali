import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { BoxIcon as PackageIcon } from '@solar-icons/react/line-duotone/box';
import { TrashBinTrashIcon as TrashIcon } from '@solar-icons/react/linear/trash-bin-trash';
import type { ReactNode } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { DetailSummary } from '@/components/ui/detail';
import { DocumentEntryFields, DocumentEntryRow } from '@/components/ui/document-entry';
import { TextField } from '@/components/ui/field';
import type { FieldErrors } from '@/hooks/use-form-submit';
import type { ReferenceOption } from '@/lib/api/master-data';
import { cn } from '@/lib/cn';
import { toPersianDigits } from '@/lib/format';
import { formatJournalAmount } from '@/lib/journal-format';
import { ReferenceField } from './reference-field';

export type InvoiceLayout = { title: string; icon: ReactNode; back?: string; onCancel?: () => void; tabs: ReactNode };

export function InvoiceSummary({ subtotal, currency, date, prefix, onDate, error, disabled, quote, children }: {
  subtotal: string | null;
  currency: string;
  date: string;
  prefix: string;
  onDate: (date: string) => void;
  error?: string;
  disabled: boolean;
  quote?: boolean;
  children: ReactNode;
}) {
  return (
    <DetailSummary label={quote ? 'خلاصهٔ پیش‌فاکتور' : 'خلاصهٔ فاکتور'}
      amountLabel={quote ? 'جمع پیش‌فاکتور' : 'جمع اقلام پیش از مالیات'}
      amount={subtotal === null ? '—' : formatJournalAmount(subtotal, 'IRR')}
      unit={subtotal === null ? undefined : currency || 'ریال'}
      extra={subtotal === null && <span role="status" className="text-sm text-muted">اقلام ناقص</span>}>
      <DocumentEntryFields className="@min-[42rem]:grid-cols-[10.5rem_minmax(0,2fr)_minmax(0,1fr)]">
        <TextField id={prefix + '-document_date'} label={quote ? 'تاریخ پیش‌فاکتور' : 'تاریخ فاکتور'}
          icon={<CalendarBlankIcon size={18} />} calendar required
          value={date} onChange={event => onDate(event.target.value)} error={error} disabled={disabled} />
        {children}
      </DocumentEntryFields>
    </DetailSummary>
  );
}

export function InvoiceLine({ prefix, index, item, items, quantity, price, currency, errors, busy, service, asset,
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
      '@min-[42rem]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_2.75rem]',
      extra && '@min-[42rem]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1.2fr)_2.75rem]',
      service && '@min-[42rem]:grid-cols-[minmax(0,2fr)_minmax(0,2fr)_minmax(0,1fr)_minmax(0,1.2fr)_2.75rem]',
    )}>
      <div className="col-span-full min-w-0 @min-[42rem]:col-span-1">
        <ReferenceField id={id + '.item_id'} label={`${service ? 'خدمت' : asset ? 'دارایی' : 'کالا'} · ${number}`}
          icon={<PackageIcon size={18} />} required value={item} placeholder="انتخاب"
          kind={service ? 'service' : 'item'} records={items} onChange={event => onItem(event.target.value)}
          error={errors[field + '.item_id']} disabled={busy} />
      </div>
      {service && extra}
      <AmountField id={id + '.quantity'} label={asset ? 'تعداد' : unit ? `مقدار (${unit})` : 'مقدار'}
        required value={quantity} disabled={busy} onValueChange={onQuantity} error={errors[field + '.quantity']} />
      <AmountField id={id + '.' + priceField} label={`قیمت واحد (${currency || 'ریال'})`} required
        value={price} disabled={busy} onValueChange={onPrice}
        error={errors[field + '.' + priceField] || errors[field + '.unit_price_irr']} />
      {!service && extra}
      {onRemove && <Button variant="ghost" className="self-end justify-self-end px-0 text-danger"
        icon={<TrashIcon size={17} aria-hidden />} aria-label={`حذف ردیف ${number}`} disabled={busy} onClick={onRemove} />}
      {children}
    </DocumentEntryRow>
  );
}
