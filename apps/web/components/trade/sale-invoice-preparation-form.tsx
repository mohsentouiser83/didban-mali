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
import { useSaleInvoicePreparation } from '@/hooks/use-sale-invoice-posting';
import { errorMessage } from '@/lib/api/messages';
import type { SaleInvoicePosting, TradeDocument, TradePostingScope } from '@/lib/api/trade-documents';
import { isSaleInvoiceBillingTiming, saleInvoiceBillingTimingLabels } from '@/lib/trade-documents';

import type { PostingPreparationProps } from './document-posting-panel';
import { SaleInvoicePostingReview } from './sale-invoice-posting-review';

export function SaleInvoicePreparationForm({ scope, invoiceId, invoice, listPage, initial, onPrepared, onCancel }:
  PostingPreparationProps<SaleInvoicePosting> & { scope: TradePostingScope; invoiceId: string; invoice: TradeDocument; listPage: number }) {
  const editor = useSaleInvoicePreparation(scope, invoiceId, initial, onPrepared);
  const entitlementError = editor.fieldErrors.entitlement_confirmed;
  const noVatError = editor.fieldErrors.no_vat_confirmed;
  const beforeDelivery = editor.billingTiming === 'before_delivery';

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
          <SaleInvoicePostingReview posting={editor.latest.data} scope={scope} listPage={listPage} />
        </VersionReview>
      ) : null}
      {editor.stale && editor.latest.data?.status === 'posted' ? (
        <div className="flex flex-wrap items-center gap-2">
          <FormMessage tone="warning">فاکتور فروش ثبت قطعی شده است.</FormMessage>
          <Button variant="secondary" onClick={() => {
            if (editor.latest.data?.status === 'posted') onPrepared(editor.latest.data);
          }}>مشاهدهٔ فاکتور ثبت‌شده</Button>
        </div>
      ) : null}
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField id="sale-invoice-preparation-billing_timing" label="زمان صدور فاکتور" required
          placeholder="انتخاب زمان صدور فاکتور" value={editor.billingTiming} disabled={editor.busy} error={editor.fieldErrors.billing_timing}
          options={Object.entries(saleInvoiceBillingTimingLabels).map(([value, label]) => ({ value, label }))}
          onChange={(event) => {
            if (isSaleInvoiceBillingTiming(event.target.value)) editor.chooseBillingTiming(event.target.value);
          }} />
        {editor.billingTiming ? (
          <p className="self-center text-sm text-muted">{beforeDelivery
            ? 'فاکتور پیش از تحویل، مبلغ دریافتنی و تعهد تحویلِ صورتحساب‌شده را ثبت می‌کند.'
            : 'فاکتور پس از تحویل به حواله‌های ثبت‌شده تطبیق می‌خورد.'}</p>
        ) : null}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField id="sale-invoice-preparation-invoice_reference" label="مرجع فاکتور فروش" icon={<HashIcon size={16} />}
          required maxLength={120} value={editor.reference} disabled={editor.busy} error={editor.fieldErrors.invoice_reference}
          onChange={(event) => editor.setReference(event.target.value)} />
        <TextField id="sale-invoice-preparation-due_date" label="تاریخ سررسید (شمسی)" calendar icon={<CalendarBlankIcon size={16} />} ltr
          value={editor.dueDate} disabled={editor.busy} error={editor.fieldErrors.due_date}
          hint="اگر سررسید نامشخص است، خالی بگذارید." onChange={(event) => editor.setDueDate(event.target.value)} />
      </div>
      <div className="min-w-0 space-y-2 rounded-control border border-border p-3">
        <CheckboxField id="sale-invoice-preparation-entitlement_confirmed" required checked={editor.entitlementConfirmed} disabled={editor.busy}
          aria-invalid={entitlementError ? true : undefined} aria-describedby={entitlementError ? 'sale-invoice-entitlement-error' : undefined}
          onChange={(event) => editor.setEntitlementConfirmed(event.target.checked)}
          label={beforeDelivery
            ? 'تأیید می‌کنم طبق قرارداد، حق دریافت وجه پیش از تحویل به شرطی جز گذشت زمان تا سررسید وابسته نیست'
            : 'تأیید می‌کنم حق دریافت وجه به شرطی جز گذشت زمان تا سررسید وابسته نیست'} />
        <FieldError id="sale-invoice-entitlement-error">{entitlementError}</FieldError>
        <TextField id="sale-invoice-preparation-entitlement_evidence" label="مرجع قطعی شدن حق دریافت وجه" icon={<FileTextIcon size={16} />}
          required maxLength={240} value={editor.entitlementEvidence} disabled={editor.busy} error={editor.fieldErrors.entitlement_evidence}
          hint={beforeDelivery ? 'مدرک حق دریافت وجه پیش از تحویل را وارد کنید.' : 'مرجع تحقق شرط قرارداد یا مدرک استحقاق دریافت وجه را وارد کنید.'}
          onChange={(event) => editor.setEntitlementEvidence(event.target.value)} />
        {beforeDelivery ? (
          <TextField id="sale-invoice-preparation-delivery_obligation_evidence" label="مرجع تعهد تحویل" icon={<FileTextIcon size={16} />}
            required maxLength={240} value={editor.deliveryObligationEvidence} disabled={editor.busy}
            error={editor.fieldErrors.delivery_obligation_evidence}
            hint="مرجع قرارداد یا مدرک تعهد تحویل این اقلام را وارد کنید."
            onChange={(event) => editor.setDeliveryObligationEvidence(event.target.value)} />
        ) : null}
      </div>
      <div className="min-w-0 space-y-2 rounded-control border border-border p-3">
        <CheckboxField id="sale-invoice-preparation-no_vat_confirmed" checked={editor.noVatConfirmed} disabled={editor.busy}
          aria-invalid={noVatError ? true : undefined} aria-describedby={noVatError ? 'sale-invoice-no-vat-error' : undefined}
          onChange={(event) => editor.setNoVatConfirmed(event.target.checked)} label="تأیید می‌کنم این فاکتور مالیات بر ارزش افزوده ندارد" />
        <FieldError id="sale-invoice-no-vat-error">{noVatError}</FieldError>
        {!editor.noVatConfirmed ? <AmountField id="sale-invoice-preparation-expected_vat_irr" label="مالیات بر ارزش افزوده (ریال)" required value={editor.vatAmount} onValueChange={editor.setVatAmount} error={editor.fieldErrors.expected_vat_irr}/> : null}
        <TextField id="sale-invoice-preparation-vat_basis" label="مبنای مستند مالیات" icon={<FileTextIcon size={16} />}
          required maxLength={240} value={editor.vatBasis} disabled={editor.busy} error={editor.fieldErrors.vat_basis}
          onChange={(event) => editor.setVatBasis(event.target.value)} />
      </div>
      <div className="space-y-3 rounded-control border border-border p-3">
        <AmountField id="sale-invoice-preparation-discount" label="تخفیف کل فاکتور (ریال)" value={editor.discount} onValueChange={editor.setDiscount} error={editor.fieldErrors.discount}/>
        {invoice.lines.map((line)=><AmountField key={line.id} id={`sale-invoice-discount-${line.id}`} label={`تخفیف ${line.item_name} (ریال)`} value={editor.lineDiscounts[line.id]??'0'} onValueChange={(value)=>editor.setLineDiscounts((current)=>({...current,[line.id]:value}))}/>)}
        <TextField id="sale-invoice-preparation-discount_evidence" label="مستند تخفیف" value={editor.discountEvidence} onChange={(e)=>editor.setDiscountEvidence(e.target.value)} error={editor.fieldErrors.discount_evidence}/>
      </div>
    </form>
  );
}
