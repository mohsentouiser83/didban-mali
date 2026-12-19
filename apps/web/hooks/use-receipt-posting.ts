'use client';

import { useState, type FormEvent } from 'react';

import { useToast } from '@/components/ui/toast';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { tradePostingVersionConflict } from '@/hooks/use-trade-posting-approval';
import { receiptPostingApi, type ReceiptPosting, type TradeDocument, type TradePostingScope } from '@/lib/api/trade-documents';
import { journalAmountIsValid } from '@/lib/journal-format';

export function useReceiptPosting(scope: TradePostingScope, receiptId: string) {
  return useResource(`receipt-posting:${scope.companyId}:${scope.orderId}:${receiptId}`, (signal) =>
    receiptPostingApi.get(scope, receiptId, signal),
  );
}

export function useReceiptPreparation(
  scope: TradePostingScope,
  receipt: TradeDocument,
  initial: ReceiptPosting | null,
  onPrepared: (next: ReceiptPosting) => void,
) {
  const toast = useToast();
  const [basis, setBasis] = useState(initial);
  const [confirmed, setConfirmed] = useState(false);
  const [inTransit, setInTransit] = useState(initial?.in_transit ?? false);
  const [controlEvidence, setControlEvidence] = useState(initial?.control_evidence ?? '');
  const [costEvidence, setCostEvidence] = useState(initial?.cost_evidence ?? '');
  const [values, setValues] = useState(() => Object.fromEntries((initial?.lines ?? []).map((line) => [line.receipt_line_id, line.value_irr])));
  const [stale, setStale] = useState(false);
  const latest = useResource(stale ? `receipt-prepare-latest:${scope.companyId}:${receipt.id}` : null, (signal) =>
    receiptPostingApi.get(scope, receipt.id, signal),
  );
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('receipt-preparation');

  function setLineValue(id: string, value: string) {
    setValues((current) => ({ ...current, [id]: value }));
  }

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
    const control = controlEvidence.trim();
    const cost = costEvidence.trim();
    if (!confirmed) errors.control_confirmed = 'انتقال کنترل کالا را تأیید کنید.';
    if (!control || control.length > 240) errors.control_evidence = 'مرجع انتقال کنترل را تا ۲۴۰ نویسه وارد کنید.';
    if (!cost || cost.length > 240) errors.cost_evidence = 'مرجع بهای موقت را تا ۲۴۰ نویسه وارد کنید.';
    const lines = receipt.lines.map((line, index) => {
      const value = values[line.id] ?? '';
      if (!journalAmountIsValid(value, 'rial')) {
        errors[`lines.${index}.value_irr`] = 'بهای کل این ردیف را به ریالِ صحیح و مثبت وارد کنید.';
      }
      return { receipt_line_id: line.id, value_irr: value };
    });
    if (!confirmed || Object.keys(errors).length) {
      reject(errors);
      return;
    }

    const saved = await submit(async () => {
      try {
        return await receiptPostingApi.prepare(scope, receipt.id, {
          version: basis?.version ?? null,
          control_confirmed: true,
          in_transit: inTransit,
          control_evidence: control,
          cost_evidence: cost,
          lines,
        });
      } catch (error) {
        if (tradePostingVersionConflict(error)) setStale(true);
        throw error;
      }
    });
    if (saved) {
      onPrepared(saved);
      toast.success('پیش‌نویس سند حسابداری رسید آماده شد.');
    }
  }

  const amounts = receipt.lines.map((line) => values[line.id] ?? '');
  const total = amounts.every((value) => journalAmountIsValid(value, 'rial'))
    ? amounts.reduce((sum, value) => sum + BigInt(value), 0n).toString()
    : null;

  return {
    confirmed, setConfirmed, inTransit, setInTransit, controlEvidence, setControlEvidence, costEvidence, setCostEvidence,
    values, setLineValue, total, busy, fieldErrors, formError, stale, latest, useLatest, onSubmit,
  };
}
