'use client';

import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';

import { Button } from '@/components/ui/button';
import { FieldError, FormMessage, TextField } from '@/components/ui/field';
import { CheckboxField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { VersionReview } from '@/components/ui/version-review';
import { dispatchEvidenceLimit, useSaleDispatchPreparation } from '@/hooks/use-sale-dispatch-posting';
import { errorMessage } from '@/lib/api/messages';
import type { SaleDispatchPosting, TradePostingScope } from '@/lib/api/trade-documents';

import type { PostingPreparationProps } from './document-posting-panel';
import { SaleDispatchPostingReview } from './sale-dispatch-posting-review';

const confirmations = [
  {
    field: 'control_confirmed', evidence: 'control_evidence',
    label: 'انتقال کنترل کالا در تاریخ حواله را تأیید می‌کنم',
    evidenceLabel: 'مرجع تحویل و انتقال کنترل', hint: undefined,
  },
  {
    field: 'contract_confirmed', evidence: 'contract_evidence',
    label: 'تأیید می‌کنم مبلغ سفارش طبق قرارداد ثابت است و در صورت وجود بخش صورتحساب‌نشده، حق دریافت وجه آن به شرطی غیر از گذشت زمان وابسته است',
    evidenceLabel: 'مرجع قرارداد و شرط دریافت وجه', hint: 'مرجع قرارداد و در صورت وجود، شرط باقی‌ماندهٔ بخش صورتحساب‌نشده را وارد کنید.',
  },
  {
    field: 'no_vat_confirmed', evidence: 'vat_basis',
    label: 'ثبت این تحویل بدون مالیات بر ارزش افزوده را تأیید می‌کنم',
    evidenceLabel: 'مبنای مستند ثبت بدون مالیات', hint: undefined,
  },
] as const;

export function SaleDispatchPreparationForm({ scope, dispatchId, listPage, initial, onPrepared, onCancel }:
  PostingPreparationProps<SaleDispatchPosting> & { scope: TradePostingScope; dispatchId: string; listPage: number }) {
  const editor = useSaleDispatchPreparation(scope, dispatchId, initial, onPrepared);

  return (
    <form noValidate onSubmit={editor.onSubmit} aria-busy={editor.busy} className="flex min-w-0 flex-col gap-4">
      {confirmations.map(({ field, evidence, label, evidenceLabel, hint }) => {
        const id = `sale-dispatch-preparation-${field}`;
        const error = editor.fieldErrors[field];
        return (
          <div key={field} className="min-w-0 space-y-2 rounded-control border border-border p-3">
            <CheckboxField id={id} required checked={editor.confirmed[field]} disabled={editor.busy}
              aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined}
              onChange={(event) => editor.setConfirmation(field, event.target.checked)} label={label} />
            <FieldError id={`${id}-error`}>{error}</FieldError>
            <TextField id={`sale-dispatch-preparation-${evidence}`} label={evidenceLabel} icon={<FileTextIcon size={16} />}
              required maxLength={dispatchEvidenceLimit} value={editor.evidence[evidence]} disabled={editor.busy} error={editor.fieldErrors[evidence]}
              hint={hint} onChange={(event) => editor.setEvidenceValue(evidence, event.target.value)} />
          </div>
        );
      })}
      <TextField id="sale-dispatch-preparation-margin_exception_reason" label="دلیل استثنای حاشیه سود (در صورت نیاز)" value={editor.marginReason} maxLength={240} onChange={(e)=>editor.setMarginReason(e.target.value)} error={editor.fieldErrors.margin_exception_reason}/>
      <FormMessage>{editor.formError}</FormMessage>
      {editor.stale && editor.latest.loading ? <SkeletonRows rows={2} label="در حال بارگذاری نسخهٔ فعلی" /> : null}
      {editor.stale && editor.latest.error ? (
        <ErrorState message={errorMessage(editor.latest.error)} action={
          <Button variant="secondary" onClick={editor.latest.reload}>تلاش دوباره</Button>
        } />
      ) : null}
      {editor.stale && editor.latest.data?.status === 'draft' ? (
        <VersionReview onAccept={editor.useLatest}>
          <SaleDispatchPostingReview posting={editor.latest.data} scope={scope} listPage={listPage} />
        </VersionReview>
      ) : null}
      {editor.stale && editor.latest.data?.status === 'posted' ? (
        <div className="flex flex-wrap items-center gap-2">
          <FormMessage tone="warning">حواله ثبت قطعی شده است.</FormMessage>
          <Button variant="secondary" onClick={() => {
            if (editor.latest.data?.status === 'posted') onPrepared(editor.latest.data);
          }}>مشاهدهٔ حوالهٔ ثبت‌شده</Button>
        </div>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        {onCancel ? <Button variant="cancel" onClick={onCancel} disabled={editor.busy}>انصراف</Button> : null}
        <Button type="submit" busy={editor.busy} disabled={editor.stale} busyLabel="در حال آماده‌سازی">آماده‌سازی پیش‌نویس سند</Button>
      </div>
    </form>
  );
}
