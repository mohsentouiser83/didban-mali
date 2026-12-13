'use client';

import { CalendarBlankIcon, FileTextIcon, HashIcon } from '@phosphor-icons/react';

import { Button } from '@/components/ui/button';
import { FieldError, FormMessage, TextField } from '@/components/ui/field';
import { CheckboxField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { VersionReview } from '@/components/ui/version-review';
import { usePurchaseInvoicePreparation } from '@/hooks/use-purchase-invoice-posting';
import { errorMessage } from '@/lib/api/messages';
import type { PurchaseInvoicePosting, TradePostingScope } from '@/lib/api/trade-documents';

import type { PostingPreparationProps } from './document-posting-panel';
import { PurchaseInvoicePostingReview } from './purchase-invoice-posting-review';

export function PurchaseInvoicePreparationForm({ scope, invoiceId, listPage, initial, onPrepared, onCancel }:
  PostingPreparationProps<PurchaseInvoicePosting> & { scope: TradePostingScope; invoiceId: string; listPage: number }) {
  const editor = usePurchaseInvoicePreparation(scope, invoiceId, initial, onPrepared);
  const noVatError = editor.fieldErrors.no_vat_confirmed;

  return (
    <form noValidate onSubmit={editor.onSubmit} aria-busy={editor.busy} className="flex min-w-0 flex-col gap-4">
      <p className="text-sm text-muted">آماده‌سازی برای فاکتور بدون مالیات بر ارزش افزوده با تطبیق کامل رسیدهای ثبت‌شده و بدون اختلاف مبلغ انجام می‌شود.</p>
      <TextField id="purchase-invoice-preparation-invoice_reference" label="مرجع فاکتور فروشنده" icon={<HashIcon size={16} />}
        required maxLength={120} value={editor.reference} disabled={editor.busy} error={editor.fieldErrors.invoice_reference}
        hint="شماره و سری را همان‌طور که در فاکتور آمده وارد کنید."
        onChange={(event) => editor.setReference(event.target.value)} />
      <div>
        <CheckboxField id="purchase-invoice-preparation-no_vat_confirmed" required checked={editor.confirmed} disabled={editor.busy}
          aria-invalid={noVatError ? true : undefined} aria-describedby={noVatError ? 'purchase-invoice-no-vat-error' : undefined}
          onChange={(event) => editor.setConfirmed(event.target.checked)} label="تأیید می‌کنم فاکتور فروشنده مالیات بر ارزش افزوده ندارد" />
        <FieldError id="purchase-invoice-no-vat-error">{noVatError}</FieldError>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField id="purchase-invoice-preparation-vat_basis" label="مبنای مستند ثبت بدون مالیات" icon={<FileTextIcon size={16} />}
          required maxLength={240} value={editor.vatBasis} disabled={editor.busy} error={editor.fieldErrors.vat_basis}
          onChange={(event) => editor.setVatBasis(event.target.value)} />
        <TextField id="purchase-invoice-preparation-due_date" label="تاریخ سررسید (شمسی)" icon={<CalendarBlankIcon size={16} />} ltr
          value={editor.dueDate} disabled={editor.busy} error={editor.fieldErrors.due_date}
          hint="اگر سررسید نامشخص است، خالی بگذارید." onChange={(event) => editor.setDueDate(event.target.value)} />
      </div>
      <FormMessage>{editor.formError}</FormMessage>
      {editor.stale && editor.latest.loading ? <SkeletonRows rows={2} label="در حال بارگذاری نسخهٔ فعلی" /> : null}
      {editor.stale && editor.latest.error ? (
        <ErrorState message={errorMessage(editor.latest.error)} action={
          <Button variant="secondary" onClick={editor.latest.reload}>تلاش دوباره</Button>
        } />
      ) : null}
      {editor.stale && editor.latest.data?.status === 'draft' ? (
        <VersionReview onAccept={editor.useLatest}>
          <PurchaseInvoicePostingReview posting={editor.latest.data} scope={scope} listPage={listPage} />
        </VersionReview>
      ) : null}
      {editor.stale && editor.latest.data?.status === 'posted' ? (
        <div className="flex flex-wrap items-center gap-2">
          <FormMessage tone="warning">فاکتور خرید ثبت قطعی شده است.</FormMessage>
          <Button variant="secondary" onClick={() => {
            if (editor.latest.data?.status === 'posted') onPrepared(editor.latest.data);
          }}>مشاهدهٔ فاکتور ثبت‌شده</Button>
        </div>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        {onCancel ? <Button variant="secondary" onClick={onCancel} disabled={editor.busy}>انصراف</Button> : null}
        <Button type="submit" busy={editor.busy} disabled={editor.stale} busyLabel="در حال آماده‌سازی">آماده‌سازی پیش‌نویس سند</Button>
      </div>
    </form>
  );
}
