'use client';

import { useState, type FormEvent } from 'react';

import { useToast } from '@/components/ui/toast';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { tradePostingVersionConflict } from '@/hooks/use-trade-posting-approval';
import { saleInvoicePostingApi, type SaleInvoiceBillingTiming, type SaleInvoicePosting, type TradePostingScope } from '@/lib/api/trade-documents';
import { parseOrderDecimal } from '@/lib/trade-orders';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

export function useSaleInvoicePosting(scope: TradePostingScope, invoiceId: string) {
  return useResource(`sale-invoice-posting:${scope.companyId}:${scope.orderId}:${invoiceId}`, (signal) =>
    saleInvoicePostingApi.get(scope, invoiceId, signal),
  );
}

export function useSaleInvoicePreparation(scope: TradePostingScope, invoiceId: string,
  initial: SaleInvoicePosting | null, onPrepared: (next: SaleInvoicePosting) => void) {
  const toast = useToast();
  const [basis, setBasis] = useState(initial);
  const [billingTiming, setBillingTiming] = useState<SaleInvoiceBillingTiming | ''>(initial ? initial.billing_timing ?? 'after_delivery' : '');
  const [reference, setReference] = useState(initial?.invoice_reference ?? '');
  const [entitlementConfirmed, setEntitlementConfirmed] = useState(false);
  const [entitlementEvidence, setEntitlementEvidence] = useState(initial?.entitlement_evidence ?? '');
  const [deliveryObligationEvidence, setDeliveryObligationEvidence] = useState(initial?.delivery_obligation_evidence ?? '');
  const [noVatConfirmed, setNoVatConfirmed] = useState(initial?.vat_irr==='0');
  const [vatAmount,setVatAmount]=useState(initial?.vat_irr??'');
  const [discount,setDiscount]=useState(()=>String((initial?.lines??[]).reduce((total,line)=>total+BigInt(line.invoice_discount_irr??'0'),0n)));
  const [lineDiscounts,setLineDiscounts]=useState<Record<string,string>>(()=>Object.fromEntries((initial?.lines??[]).map((line)=>[line.invoice_line_id,line.line_discount_irr??'0'])));
  const [discountEvidence,setDiscountEvidence]=useState(initial?.discount_evidence??'');
  const [vatBasis, setVatBasis] = useState(initial?.vat_basis ?? '');
  const [dueDate, setDueDate] = useState(() => initial?.due_date ? journalDateInput(initial.due_date) : '');
  const [stale, setStale] = useState(false);
  const latest = useResource(stale ? `sale-invoice-prepare-latest:${scope.companyId}:${invoiceId}` : null, (signal) =>
    saleInvoicePostingApi.get(scope, invoiceId, signal),
  );
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('sale-invoice-preparation');

  function useLatest() {
    if (!latest.data || latest.data.status === 'posted') return;
    setBasis(latest.data);
    setStale(false);
    clearErrors();
  }

  function chooseBillingTiming(value: SaleInvoiceBillingTiming) {
    setBillingTiming(value);
    setEntitlementConfirmed(false);
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || stale) return;

    const errors: FieldErrors = {};
    const invoiceReference = reference.trim();
    const entitlement = entitlementEvidence.trim();
    const obligation = deliveryObligationEvidence.trim();
    const vat = vatBasis.trim();
    const hasDueDate = Boolean(dueDate.trim());
    const due = hasDueDate ? journalDateToIso(dueDate) : null;
    if (!billingTiming) errors.billing_timing = 'زمان صدور فاکتور را انتخاب کنید.';
    if (!invoiceReference || invoiceReference.length > 120) errors.invoice_reference = 'مرجع فاکتور فروش را تا ۱۲۰ نویسه وارد کنید.';
    if (hasDueDate && !due) errors.due_date = 'تاریخ سررسید شمسی را به صورت سال/ماه/روز وارد کنید.';
    if (!entitlementConfirmed) errors.entitlement_confirmed = 'قطعی شدن حق دریافت وجه را تأیید کنید.';
    if (!entitlement || entitlement.length > 240) errors.entitlement_evidence = 'مرجع قطعی شدن حق دریافت وجه را تا ۲۴۰ نویسه وارد کنید.';
    if (billingTiming === 'before_delivery' && (!obligation || obligation.length > 240)) {
      errors.delivery_obligation_evidence = 'مرجع تعهد تحویل را تا ۲۴۰ نویسه وارد کنید.';
    }
    const vatValue=parseOrderDecimal(vatAmount);
    if (!noVatConfirmed&&(!vatValue||vatValue==='0')) errors.expected_vat_irr='مبلغ مالیات مثبت را وارد کنید.';
    const invoiceDiscount=parseOrderDecimal(discount);
    const discounts=Object.entries(lineDiscounts).map(([invoice_line_id,amount])=>({invoice_line_id,amount_irr:parseOrderDecimal(amount||'0')}));
    if(invoiceDiscount===null||discounts.some((line)=>line.amount_irr===null))errors.discount='مبالغ تخفیف را بررسی کنید.';
    const hasDiscount=invoiceDiscount!=='0'||discounts.some((line)=>line.amount_irr!=='0');
    if(hasDiscount&&!discountEvidence.trim())errors.discount_evidence='مدرک تخفیف را وارد کنید.';
    if (!vat || vat.length > 240) errors.vat_basis = 'مبنای مستند را تا ۲۴۰ نویسه وارد کنید.';
    if (!billingTiming || Object.keys(errors).length) {
      reject(errors);
      return;
    }

    const saved = await submit(async () => {
      try {
        return await saleInvoicePostingApi.prepare(scope, invoiceId, {
          version: basis?.version ?? null,
          invoice_reference: invoiceReference,
          entitlement_confirmed: true,
          entitlement_evidence: entitlement,
          no_vat_confirmed: noVatConfirmed,
          expected_vat_irr: noVatConfirmed?null:vatValue,
          discount:hasDiscount?{invoice_irr:invoiceDiscount!,lines:discounts.filter((line)=>line.amount_irr!==null&&line.amount_irr!=='0').map((line)=>({...line,amount_irr:line.amount_irr!})),evidence:discountEvidence.trim()}:null,
          vat_basis: vat,
          due_date: due,
          billing_timing: billingTiming,
          delivery_obligation_evidence: billingTiming === 'before_delivery' ? obligation : null,
        });
      } catch (error) {
        if (tradePostingVersionConflict(error)) setStale(true);
        throw error;
      }
    });
    if (saved) {
      onPrepared(saved);
      toast.success('پیش‌نویس سند حسابداری فاکتور فروش آماده شد.');
    }
  }

  return {
    reference, setReference, entitlementConfirmed, setEntitlementConfirmed, entitlementEvidence, setEntitlementEvidence,
    billingTiming, chooseBillingTiming, deliveryObligationEvidence, setDeliveryObligationEvidence,
    noVatConfirmed, setNoVatConfirmed, vatAmount,setVatAmount,discount,setDiscount,lineDiscounts,setLineDiscounts,discountEvidence,setDiscountEvidence,vatBasis, setVatBasis, dueDate, setDueDate,
    busy, fieldErrors, formError, stale, latest, useLatest, onSubmit,
  };
}
