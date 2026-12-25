import { useLayoutEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { FxRate } from '@/lib/api/fx-rates';
import { masterApi } from '@/lib/api/master-data';
import { salesQuotesApi, type QuoteInput } from '@/lib/api/sales-quotes';
import { createDirectInvoice, type DirectInvoiceInput } from '@/lib/api/trade-documents';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { invoiceCosts, type InvoiceCostDraft } from '@/lib/trade-documents';
import type { InvoiceType } from '@/lib/trade-navigation';
import { orderDraftSubtotal, parseOrderDecimal, tradeOrderPath } from '@/lib/trade-orders';
import { useFormSubmit, type FieldErrors } from './use-form-submit';
import { useResource } from './use-resource';
import { useTradeDocumentWarehouses } from './use-trade-documents';
import { useTradeDraftRequestKey, useTradeOrderOptions } from './use-trade-orders';

type Line = {
  key: string;
  itemId: string;
  quantity: string;
  price: string;
  discount: string;
  priceRuleId: string | null;
};

function newLine(): Line {
  return { key: crypto.randomUUID(), itemId: '', quantity: '1', price: '', discount: '', priceRuleId: null };
}

export function useInvoiceSubmit(prefix: string, onBusy: (busy: boolean) => void) {
  const form = useFormSubmit(prefix, { quoted_on: 'document_date', customer_id: 'counterparty_id' });
  useLayoutEffect(() => {
    if (form.busy) {
      onBusy(true);
      return () => onBusy(false);
    }
  }, [form.busy, onBusy]);
  return form;
}

export function useInvoiceDraft(kind: InvoiceType, onBusy: (busy: boolean) => void) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const toast = useToast();
  const quote = kind === 'quote';
  const prefix = 'invoice-' + kind;
  const form = useInvoiceSubmit(prefix, onBusy);
  const options = useTradeOrderOptions();
  const warehouses = useTradeDocumentWarehouses(id, !quote && can('warehouses', 'view'));
  const [date, setDate] = useState(journalDateInput);
  const [validUntil, setValidUntil] = useState(journalDateInput);
  const [party, setParty] = useState('');
  const [branch, setBranch] = useState('');
  const [warehouse, setWarehouse] = useState('');
  const [currency, setCurrency] = useState('');
  const [rate, setRate] = useState<FxRate | null>(null);
  const [lines, setLines] = useState<Line[]>(() => [newLine()]);
  const [costs, setCosts] = useState<InvoiceCostDraft[]>([]);
  const requestKey = useTradeDraftRequestKey();
  const profile = useResource(quote && party && can('counterparties', 'view') ? `order-party-profile:${id}:${party}` : null,
    signal => masterApi.counterpartyProfile(id, party, signal));
  const eligible = (warehouses.data ?? []).filter(row => !row.branch_id || !branch || row.branch_id === branch);
  const subtotal = quote ? orderDraftSubtotal(lines.map(line => ({ quantity: line.quantity, unit_price_irr: line.price }))) : null;

  function clearPrices() {
    setLines(current => current.map(line => ({ ...line, priceRuleId: null })));
  }

  function update(key: string, changes: Partial<Line>) {
    setLines(current => current.map(line => line.key === key ? { ...line, priceRuleId: null, ...changes } : line));
  }

  async function save() {
    const errors: FieldErrors = {};
    const iso = journalDateToIso(date);
    const validity = quote ? journalDateToIso(validUntil) : null;
    if (!iso) errors.document_date = 'تاریخ معتبر وارد کنید.';
    if (quote && (!validity || (iso && validity < iso))) errors.valid_until = 'تاریخ اعتبار باید برابر یا بعد از تاریخ پیش‌فاکتور باشد.';
    if (!party) errors.counterparty_id = kind === 'purchase' ? 'تأمین‌کننده را انتخاب کنید.' : 'مشتری را انتخاب کنید.';
    if (options.branchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!quote && !warehouse) errors.warehouse_id = 'انبار را انتخاب کنید.';
    if (currency && (!rate || rate.currency_code !== currency)) errors.rate_version = 'نسخه نرخ را انتخاب کنید.';
    const entries = lines.map((line, index) => {
      const quantity = parseOrderDecimal(line.quantity);
      const price = parseOrderDecimal(line.price, Boolean(currency));
      const discount = parseOrderDecimal(line.discount || '0', Boolean(currency));
      const field = `lines.${index}`;
      if (!line.itemId) errors[field + '.item_id'] = 'کالا را انتخاب کنید.';
      if (!quantity || quantity === '0') errors[field + '.quantity'] = 'مقدار مثبت وارد کنید.';
      if (price === null) errors[field + (currency ? '.unit_price_currency' : '.unit_price_irr')] = 'قیمت معتبر وارد کنید.';
      if (discount === null) errors[field + '.unit_discount'] = 'تخفیف معتبر وارد کنید.';
      return { item_id: line.itemId, quantity: quantity ?? '', price: price ?? '', discount, rule: line.priceRuleId };
    });
    const normalizedCosts = invoiceCosts(costs, errors);
    if (Object.keys(errors).length || !iso) return form.reject(errors);
    if (kind === 'quote') {
      if (!validity) return;
      const body: QuoteInput = {
        quoted_on: iso, valid_until: validity, branch_id: branch || null, customer_id: party,
        lines: entries.map(line => ({
          item_id: line.item_id, quantity: line.quantity, unit_price_irr: line.price,
          ...(line.rule ? { price_rule_id: line.rule } : {}),
        })),
      };
      const saved = await form.submit(() => salesQuotesApi.create(id, body, requestKey(body)));
      if (saved) {
        toast.success('پیش‌فاکتور ثبت شد.');
        router.push(`/companies/${id}/sales/quotes`);
      }
      return;
    }
    const body: DirectInvoiceInput = {
      document_date: iso, branch_id: branch || null, counterparty_id: party, warehouse_id: warehouse,
      lines: entries.map(line => ({
        item_id: line.item_id, quantity: line.quantity,
        ...(currency ? { unit_price_currency: line.price } : { unit_price_irr: line.price }),
        ...(kind === 'purchase' && line.discount && line.discount !== '0' ? { unit_discount: line.discount } : {}),
      })),
      ...(currency && rate ? { currency_code: currency, rate_effective_date: rate.effective_date,
        rate_version: rate.version, rate_irr: rate.rate_irr, rate_source: rate.source } : {}),
      ...(normalizedCosts.length ? { costs: normalizedCosts } : {}),
    };
    const saved = await form.submit(() => createDirectInvoice(id, kind, body, requestKey(body)));
    if (saved) router.push(`${tradeOrderPath(id, kind)}/${saved.order_id}/documents/invoice/${saved.invoice.id}`);
  }

  return {
    ...form, options, warehouses, eligible, prefix, date, validUntil, setValidUntil, party, branch, warehouse,
    currency, rate, setRate, lines, update, costs, setCosts, subtotal, save,
    defaultGroup: profile.data?.details.price_group ?? '',
    changeDate(value: string) { setDate(value); setRate(null); clearPrices(); },
    changeParty(value: string) { setParty(value); clearPrices(); },
    changeBranch(value: string) { setBranch(value); setWarehouse(''); clearPrices(); },
    changeWarehouse(value: string) {
      setWarehouse(value);
      const selected = eligible.find(row => row.id === value);
      if (selected?.branch_id && !branch) setBranch(selected.branch_id);
    },
    changeCurrency(value: string) {
      setCurrency(value);
      setLines(current => current.map(line => ({ ...line, price: '', discount: '' })));
    },
    addLine() {
      setLines(current => [...current, newLine()]);
      window.setTimeout(() => document.getElementById(`${prefix}-lines.${lines.length}.item_id`)?.focus(), 0);
    },
    removeLine(key: string) {
      form.clearErrors();
      setLines(current => current.filter(line => line.key !== key));
    },
  };
}
