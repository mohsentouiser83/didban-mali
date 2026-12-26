import { useState } from 'react';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { Settlement } from '@/lib/api/settlements';
import { stageTwoApi, type OpenItem } from '@/lib/api/stage-two';
import { currencyDecimal, positiveRials, scaledCurrency, settlementRials } from '@/lib/settlement-amounts';
import { formatJournalAmount } from '@/lib/journal-format';
import { parseOrderDecimal } from '@/lib/trade-orders';
import type { FieldErrors } from './use-form-submit';
import { useResource } from './use-resource';

type Allocation = { invoice_id: string; amount_irr: string; original_amount?: string };
type DraftAmounts = Record<string, string>;

function reviewAllocations(item: Settlement, rows: OpenItem[], values: DraftAmounts) {
  const allocations: Allocation[] = [];
  const errors: FieldErrors = {};
  const foreign = Boolean(item.currency_code);
  const principal = foreign ? scaledCurrency(item.original_amount!) : BigInt(item.amount_irr);
  let allocated = 0n;
  let carryingTotal = 0n;
  for (const row of rows) {
    const value = values[row.invoice_id];
    if (!value || /^0+$/.test(value)) continue;
    const field = `allocations.${row.invoice_id}`;
    const original = foreign ? parseOrderDecimal(value, true) : null;
    const amount = foreign ? settlementRials(value, row.carrying_rate_irr ?? '') : value;
    if (original === '0') continue;
    if (foreign && !original) {
      errors[field] = 'مبلغ ارزی مثبت با حداکثر ۱۰ رقم اعشار وارد کنید.';
      continue;
    }
    if (!amount || !positiveRials(amount)) {
      errors[field] = foreign ? 'معادل دفتری باید به ریال کامل باشد.' : 'مبلغ مثبت ریالی بدون اعشار وارد کنید.';
      continue;
    }
    if (original && !settlementRials(original, item.settlement_rate_irr ?? '')) {
      errors[field] = 'معادل تخصیص با نرخ تسویه باید به ریال کامل باشد.';
      continue;
    }
    const part = original ? scaledCurrency(original) : BigInt(amount);
    if (BigInt(amount) > BigInt(row.open_irr) || (original && (!row.open_original_amount || part > scaledCurrency(row.open_original_amount)))) {
      errors[field] = 'مبلغ تخصیص از ماندهٔ فاکتور بیشتر است.';
      continue;
    }
    allocated += part;
    carryingTotal += BigInt(amount);
    if (carryingTotal >= 10n ** 24n) errors[field] = 'جمع مبلغ دفتری باید حداکثر ۲۴ رقم باشد.';
    if (allocated > principal) errors[field] = 'جمع تخصیص از مبلغ سند بیشتر است.';
    if (allocations.length >= 100) errors[field] = 'حداکثر ۱۰۰ فاکتور را انتخاب کنید.';
    allocations.push({ invoice_id: row.invoice_id, amount_irr: amount, ...(original ? { original_amount: original } : {}) });
  }
  if (Object.keys(values).some(id => values[id] && !rows.some(row => row.invoice_id === id))) {
    errors.allocations = 'یکی از فاکتورهای انتخاب‌شده دیگر در مانده‌های باز نیست. تخصیص را بازبینی کنید.';
  }
  const remaining = Object.keys(errors).length ? null : principal - allocated;
  const formattedRemaining = remaining === null ? null : formatJournalAmount(
    foreign ? currencyDecimal(remaining) : remaining.toString(), 'IRR',
  );
  if (foreign && remaining !== null && remaining > 0n && !item.sales_order_id && !item.purchase_order_id) {
    errors.allocations = 'مبلغ ارزی را کامل تخصیص دهید یا برای پیش‌پرداخت یا پیش‌دریافت، سفارش مرتبط را مشخص کنید.';
  }
  return { allocations, errors, remaining, formattedRemaining };
}

export function useSettlementAllocations(item: Settlement, enabled: boolean) {
  const { company: { company_id: id } } = useCompany();
  const [values, setValues] = useState<DraftAmounts>(() => Object.fromEntries(item.allocations.map(row => [
    row.invoice_id, item.currency_code ? row.original_amount ?? '' : row.amount_irr,
  ])));
  const query = new URLSearchParams({ as_of: item.settlement_date, counterparty_id: item.counterparty_id });
  const openItems = useResource(enabled ? `settlement-items:${id}:${item.id}:${item.version}` : null,
    signal => stageTwoApi.openItems(id, item.direction, query, signal));
  const order = item.sales_order_id ?? item.purchase_order_id;
  const rows = (openItems.data ?? []).filter(row => (row.currency_code ?? 'IRR') === (item.currency_code ?? 'IRR')
    && (!order || row.order_id === order)
    && (row.order_id !== null || row.branch_id === item.branch_id));
  const review = reviewAllocations(item, rows, values);
  const saved = new Map(item.allocations.map(row => [row.invoice_id, item.currency_code ? row.original_amount : row.amount_irr]));
  const dirty = Object.entries(values).some(([invoice, value]) => value !== (saved.get(invoice) ?? ''));
  return {
    ...review, openItems, rows, values, dirty,
    change(invoice: string, value: string) { setValues(current => ({ ...current, [invoice]: value })); },
  };
}
