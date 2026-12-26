'use client';

import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';
import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';

import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { FieldError, FormMessage, TextField } from '@/components/ui/field';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { VersionReview } from '@/components/ui/version-review';
import { usePurchaseInvoicePreparation } from '@/hooks/use-purchase-invoice-posting';
import { errorMessage } from '@/lib/api/messages';
import type { PurchaseInvoicePosting, TradeDocument, TradePostingScope } from '@/lib/api/trade-documents';

import type { PostingPreparationProps } from './document-posting-panel';
import { PurchaseInvoicePostingReview } from './purchase-invoice-posting-review';

export function PurchaseInvoicePreparationForm({ scope, invoiceId, invoice, listPage, initial, onPrepared, onCancel }:
  PostingPreparationProps<PurchaseInvoicePosting> & { scope: TradePostingScope; invoiceId: string; invoice: TradeDocument; listPage: number }) {
  const editor = usePurchaseInvoicePreparation(scope, invoiceId, initial, onPrepared);
  const noVatError = editor.fieldErrors.no_vat_confirmed;

  return (
    <form noValidate onSubmit={editor.onSubmit} aria-busy={editor.busy} className="flex min-w-0 flex-col gap-4">
      <div className="flex flex-wrap justify-end gap-2">
        {onCancel ? <Button variant="cancel" onClick={onCancel} disabled={editor.busy}>انصراف</Button> : null}
        <Button type="submit" busy={editor.busy} disabled={editor.stale} busyLabel="در حال آماده‌سازی">آماده‌سازی پیش‌نویس سند</Button>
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
      <TextField id="purchase-invoice-preparation-invoice_reference" label="مرجع فاکتور فروشنده" icon={<HashIcon size={16} />}
        required maxLength={120} value={editor.reference} disabled={editor.busy} error={editor.fieldErrors.invoice_reference}
        hint="شماره و سری را همان‌طور که در فاکتور آمده وارد کنید."
        onChange={(event) => editor.setReference(event.target.value)} />
      <div>
        <CheckboxField id="purchase-invoice-preparation-no_vat_confirmed" checked={editor.confirmed} disabled={editor.busy}
          aria-invalid={noVatError ? true : undefined} aria-describedby={noVatError ? 'purchase-invoice-no-vat-error' : undefined}
          onChange={(event) => editor.setConfirmed(event.target.checked)} label="تأیید می‌کنم فاکتور فروشنده مالیات بر ارزش افزوده ندارد" />
        <FieldError id="purchase-invoice-no-vat-error">{noVatError}</FieldError>
      </div>
      {!editor.confirmed?<div className="space-y-3 rounded-control border border-border p-3"><AmountField id="purchase-invoice-preparation-expected_vat_irr" label="مالیات بر ارزش افزوده (ریال)" required value={editor.vatAmount} onValueChange={editor.setVatAmount} error={editor.fieldErrors.expected_vat_irr}/><SelectField id="purchase-invoice-vat-treatment" label="وضعیت بازیافت مالیات" value={editor.vatTreatment} options={[{value:'recoverable',label:'قابل بازیافت'},{value:'nonrecoverable',label:'غیرقابل بازیافت'},{value:'mixed',label:'ترکیبی'}]} onChange={(e)=>editor.setVatTreatment(e.target.value as 'recoverable'|'nonrecoverable'|'mixed')}/>{editor.vatTreatment==='mixed'?invoice.lines.map((line)=><CheckboxField key={line.id} id={`purchase-vat-${line.id}`} label={`غیرقابل بازیافت · ${line.item_name}`} checked={editor.nonrecoverableLines.includes(line.id)} onChange={(e)=>editor.setNonrecoverableLines((current)=>e.target.checked?[...current,line.id]:current.filter((id)=>id!==line.id))}/>):null}</div>:null}
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField id="purchase-invoice-preparation-vat_basis" label="مبنای مستند مالیات" icon={<FileTextIcon size={16} />}
          required maxLength={240} value={editor.vatBasis} disabled={editor.busy} error={editor.fieldErrors.vat_basis}
          onChange={(event) => editor.setVatBasis(event.target.value)} />
        <TextField id="purchase-invoice-preparation-due_date" label="تاریخ سررسید (شمسی)" calendar icon={<CalendarBlankIcon size={16} />} ltr
          value={editor.dueDate} disabled={editor.busy} error={editor.fieldErrors.due_date}
          hint="اگر سررسید نامشخص است، خالی بگذارید." onChange={(event) => editor.setDueDate(event.target.value)} />
      </div>
    </form>
  );
}
