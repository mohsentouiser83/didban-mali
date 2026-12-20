'use client';

import { useState, type FormEvent } from 'react';

import { useToast } from '@/components/ui/toast';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { tradePostingVersionConflict } from '@/hooks/use-trade-posting-approval';
import { purchaseInvoicePostingApi, type PurchaseInvoicePosting, type TradePostingScope } from '@/lib/api/trade-documents';
import { parseOrderDecimal } from '@/lib/trade-orders';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

export function usePurchaseInvoicePosting(scope: TradePostingScope, invoiceId: string) {
  return useResource(`purchase-invoice-posting:${scope.companyId}:${scope.orderId}:${invoiceId}`, (signal) =>
    purchaseInvoicePostingApi.get(scope, invoiceId, signal),
  );
}

export function usePurchaseInvoicePreparation(scope: TradePostingScope, invoiceId: string,
  initial: PurchaseInvoicePosting | null, onPrepared: (next: PurchaseInvoicePosting) => void) {
  const toast = useToast();
  const [basis, setBasis] = useState(initial);
  const [reference, setReference] = useState(initial?.invoice_reference ?? '');
  const [confirmed, setConfirmed] = useState(initial?.vat_irr==='0');
  const [vatAmount,setVatAmount]=useState(initial?.vat_irr??'');
  const [vatTreatment,setVatTreatment]=useState<'recoverable'|'nonrecoverable'|'mixed'>(initial?.nonrecoverable_vat_irr&&initial.nonrecoverable_vat_irr!=='0'?'nonrecoverable':'recoverable');
  const [nonrecoverableLines,setNonrecoverableLines]=useState<string[]>([]);
  const [vatBasis, setVatBasis] = useState(initial?.vat_basis ?? '');
  const [dueDate, setDueDate] = useState(() => initial?.due_date ? journalDateInput(initial.due_date) : '');
  const [stale, setStale] = useState(false);
  const latest = useResource(stale ? `purchase-invoice-prepare-latest:${scope.companyId}:${invoiceId}` : null, (signal) =>
    purchaseInvoicePostingApi.get(scope, invoiceId, signal),
  );
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('purchase-invoice-preparation');

  function useLatest() {
    if (!latest.data || latest.data.status === 'posted') return;
    setBasis(latest.data);
    setStale(false);
    clearErrors();
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || stale) return;

    const errors: FieldErrors = {};
    const invoiceReference = reference.trim();
    const vatEvidence = vatBasis.trim();
    const hasDueDate = Boolean(dueDate.trim());
    const due = hasDueDate ? journalDateToIso(dueDate) : null;
    if (!invoiceReference || invoiceReference.length > 120) errors.invoice_reference = 'مرجع فاکتور فروشنده را تا ۱۲۰ نویسه وارد کنید.';
    const vat=parseOrderDecimal(vatAmount);
    if(!confirmed&&(!vat||vat==='0'))errors.expected_vat_irr='مبلغ مالیات مثبت را وارد کنید.';
    if(!confirmed&&vatTreatment==='mixed'&&!nonrecoverableLines.length)errors.nonrecoverable_vat_line_ids='ردیف‌های مالیات غیرقابل بازیافت را انتخاب کنید.';
    if (!vatEvidence || vatEvidence.length > 240) errors.vat_basis = 'مبنای مستند را تا ۲۴۰ نویسه وارد کنید.';
    if (hasDueDate && !due) errors.due_date = 'تاریخ سررسید شمسی را به‌صورت سال/ماه/روز وارد کنید.';
    if (Object.keys(errors).length) {
      reject(errors);
      return;
    }

    const saved = await submit(async () => {
      try {
        return await purchaseInvoicePostingApi.prepare(scope, invoiceId, {
          version: basis?.version ?? null,
          invoice_reference: invoiceReference,
          no_vat_confirmed: confirmed,
          expected_vat_irr: confirmed?null:vat,
          recoverable_vat_confirmed: !confirmed&&vatTreatment==='recoverable',
          nonrecoverable_vat_confirmed: !confirmed&&vatTreatment==='nonrecoverable',
          nonrecoverable_vat_line_ids: !confirmed&&vatTreatment==='mixed'?nonrecoverableLines:[],
          vat_basis: vatEvidence,
          due_date: due,
        });
      } catch (error) {
        if (tradePostingVersionConflict(error)) setStale(true);
        throw error;
      }
    });
    if (saved) {
      onPrepared(saved);
      toast.success('پیش‌نویس سند حسابداری فاکتور خرید آماده شد.');
    }
  }

  return {
    reference, setReference, confirmed, setConfirmed, vatAmount,setVatAmount,vatTreatment,setVatTreatment,nonrecoverableLines,setNonrecoverableLines,vatBasis, setVatBasis, dueDate, setDueDate,
    busy, fieldErrors, formError, stale, latest, useLatest, onSubmit,
  };
}
