'use client';

import { useState, type FormEvent } from 'react';

import { useToast } from '@/components/ui/toast';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { tradePostingVersionConflict } from '@/hooks/use-trade-posting-approval';
import { saleDispatchPostingApi, type SaleDispatchPosting, type TradePostingScope } from '@/lib/api/trade-documents';

export const dispatchEvidenceLimit = 240;

type DispatchConfirmations = Record<'control_confirmed' | 'contract_confirmed' | 'no_vat_confirmed', boolean>;
type DispatchEvidence = Pick<SaleDispatchPosting, 'control_evidence' | 'contract_evidence' | 'vat_basis'>;

export function useSaleDispatchPosting(scope: TradePostingScope, dispatchId: string) {
  return useResource(`sale-dispatch-posting:${scope.companyId}:${scope.orderId}:${dispatchId}`, (signal) =>
    saleDispatchPostingApi.get(scope, dispatchId, signal),
  );
}

export function useSaleDispatchPreparation(scope: TradePostingScope, dispatchId: string,
  initial: SaleDispatchPosting | null, onPrepared: (next: SaleDispatchPosting) => void) {
  const toast = useToast();
  const [basis, setBasis] = useState(initial);
  const [marginReason,setMarginReason]=useState(initial?.margin_review?.exception_reason??'');
  const [confirmed, setConfirmed] = useState<DispatchConfirmations>({
    control_confirmed: false, contract_confirmed: false, no_vat_confirmed: false,
  });
  const [evidence, setEvidence] = useState<DispatchEvidence>({
    control_evidence: initial?.control_evidence ?? '',
    contract_evidence: initial?.contract_evidence ?? '',
    vat_basis: initial?.vat_basis ?? '',
  });
  const [stale, setStale] = useState(false);
  const latest = useResource(stale ? `sale-dispatch-prepare-latest:${scope.companyId}:${dispatchId}` : null, (signal) =>
    saleDispatchPostingApi.get(scope, dispatchId, signal),
  );
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('sale-dispatch-preparation');

  function setConfirmation(field: keyof DispatchConfirmations, value: boolean) {
    setConfirmed((current) => ({ ...current, [field]: value }));
  }

  function setEvidenceValue(field: keyof DispatchEvidence, value: string) {
    setEvidence((current) => ({ ...current, [field]: value }));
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
    const control = evidence.control_evidence.trim();
    const contract = evidence.contract_evidence.trim();
    const vat = evidence.vat_basis.trim();
    if (!confirmed.control_confirmed) errors.control_confirmed = 'انتقال کنترل کالا در تاریخ حواله را تأیید کنید.';
    if (!control || control.length > dispatchEvidenceLimit) errors.control_evidence = 'مرجع تحویل و انتقال کنترل را تا ۲۴۰ نویسه وارد کنید.';
    if (!confirmed.contract_confirmed) errors.contract_confirmed = 'قیمت ثابت قرارداد و شرط دریافت وجه را تأیید کنید.';
    if (!contract || contract.length > dispatchEvidenceLimit) errors.contract_evidence = 'مرجع قیمت توافق‌شده را تا ۲۴۰ نویسه وارد کنید.';
    if (!confirmed.no_vat_confirmed) errors.no_vat_confirmed = 'ثبت بدون مالیات بر ارزش افزوده را تأیید کنید.';
    if (!vat || vat.length > dispatchEvidenceLimit) errors.vat_basis = 'مبنای مستند را تا ۲۴۰ نویسه وارد کنید.';
    if (Object.keys(errors).length) {
      reject(errors);
      return;
    }

    const saved = await submit(async () => {
      try {
        return await saleDispatchPostingApi.prepare(scope, dispatchId, {
          version: basis?.version ?? null,
          control_confirmed: true,
          control_evidence: control,
          contract_confirmed: true,
          contract_evidence: contract,
          no_vat_confirmed: true,
          vat_basis: vat,
          margin_exception_reason:marginReason.trim()||null,
        });
      } catch (error) {
        if (tradePostingVersionConflict(error)) setStale(true);
        throw error;
      }
    });
    if (saved) {
      onPrepared(saved);
      toast.success('پیش‌نویس سند حسابداری حواله آماده شد.');
    }
  }

  return {
    confirmed, evidence, marginReason,setMarginReason,setConfirmation, setEvidenceValue, busy, fieldErrors, formError, stale, latest, useLatest, onSubmit,
  };
}
