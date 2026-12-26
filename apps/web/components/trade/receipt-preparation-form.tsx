'use client';

import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';
import { TagIcon } from '@solar-icons/react/line-duotone/tag';

import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { FieldError, FormMessage, TextField } from '@/components/ui/field';
import { PanelTitle } from '@/components/ui/panel';
import { CheckboxField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { VersionReview } from '@/components/ui/version-review';
import { useReceiptPreparation } from '@/hooks/use-receipt-posting';
import { errorMessage } from '@/lib/api/messages';
import type { ReceiptPosting, TradeDocument, TradePostingScope } from '@/lib/api/trade-documents';
import { toPersianDigits } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';

import { ReceiptPostingReview } from './receipt-posting-review';

export function ReceiptPreparationForm({ scope, receipt, initial, onPrepared, onCancel }: {
  scope: TradePostingScope;
  receipt: TradeDocument;
  initial: ReceiptPosting | null;
  onPrepared: (next: ReceiptPosting) => void;
  onCancel?: () => void;
}) {
  const editor = useReceiptPreparation(scope, receipt, initial, onPrepared);
  const checkboxError = editor.fieldErrors.control_confirmed;

  return (
    <form noValidate onSubmit={editor.onSubmit} aria-busy={editor.busy} className="flex min-w-0 flex-col gap-4">
      <div>
        <CheckboxField id="receipt-preparation-control_confirmed" required checked={editor.confirmed} disabled={editor.busy}
          aria-invalid={checkboxError ? true : undefined} aria-describedby={checkboxError ? 'receipt-control-confirmed-error' : undefined}
          onChange={(event) => editor.setConfirmed(event.target.checked)} label="انتقال کنترل کالا در تاریخ رسید را تأیید می‌کنم" />
        <FieldError id="receipt-control-confirmed-error">{checkboxError}</FieldError>
      </div>
      <CheckboxField id="receipt-preparation-in_transit" checked={editor.inTransit} disabled={editor.busy}
        onChange={(event) => editor.setInTransit(event.target.checked)} label="کالا هنوز در راه است و تحویل فیزیکی انجام نشده" />
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField id="receipt-preparation-control_evidence" label="مرجع انتقال کنترل" icon={<FileTextIcon size={16} />}
          required maxLength={240} value={editor.controlEvidence} disabled={editor.busy} error={editor.fieldErrors.control_evidence}
          onChange={(event) => editor.setControlEvidence(event.target.value)} />
        <TextField id="receipt-preparation-cost_evidence" label="مرجع بهای موقت" icon={<FileTextIcon size={16} />}
          required maxLength={240} value={editor.costEvidence} disabled={editor.busy} error={editor.fieldErrors.cost_evidence}
          onChange={(event) => editor.setCostEvidence(event.target.value)} />
      </div>
      <PanelTitle>بهای موقت اقلام رسید</PanelTitle>
      <div className="grid min-w-0 gap-3 sm:grid-cols-2">
        {receipt.lines.map((line, index) => {
          const field = `lines.${index}.value_irr`;
          const position = toPersianDigits(String(line.position));
          return (
            <div className="min-w-0 rounded-control border border-border p-3" key={line.id}>
              <AmountField id={`receipt-preparation-${field}`} label={`بهای کل ردیف ${position} (ریال)`} icon={<TagIcon size={16} />}
                required value={editor.values[line.id] ?? ''} disabled={editor.busy} error={editor.fieldErrors[field]}
                hint={`${line.item_name} · ${formatOrderQuantity(line.quantity)} ${line.unit}`}
                onValueChange={(value) => editor.setLineValue(line.id, value)} />
            </div>
          );
        })}
      </div>
      {editor.total !== null ? (
        <p className="self-end text-sm font-medium tabular-nums">جمع بهای موقت <bdi>{formatOrderAmount(editor.total)}</bdi></p>
      ) : null}
      <FormMessage>{editor.formError}</FormMessage>
      {editor.stale && editor.latest.loading ? <SkeletonRows rows={2} label="در حال بارگذاری نسخهٔ فعلی" /> : null}
      {editor.stale && editor.latest.error ? (
        <ErrorState message={errorMessage(editor.latest.error)} action={
          <Button variant="secondary" onClick={editor.latest.reload}>تلاش دوباره</Button>
        } />
      ) : null}
      {editor.stale && editor.latest.data?.status === 'draft' ? (
        <VersionReview onAccept={editor.useLatest}><ReceiptPostingReview posting={editor.latest.data} /></VersionReview>
      ) : null}
      {editor.stale && editor.latest.data?.status === 'posted' ? (
        <div className="flex flex-wrap items-center gap-2">
          <FormMessage tone="warning">رسید ثبت قطعی شده است.</FormMessage>
          <Button variant="secondary" onClick={() => {
            if (editor.latest.data?.status === 'posted') onPrepared(editor.latest.data);
          }}>مشاهدهٔ رسید ثبت‌شده</Button>
        </div>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        {onCancel ? <Button variant="cancel" onClick={onCancel} disabled={editor.busy}>انصراف</Button> : null}
        <Button type="submit" busy={editor.busy} disabled={editor.stale} busyLabel="در حال آماده‌سازی">آماده‌سازی پیش‌نویس سند</Button>
      </div>
    </form>
  );
}
