import { useLayoutEffect, useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { fixedAssetsApi } from '@/lib/api/fixed-assets';
import type { FxRate } from '@/lib/api/fx-rates';
import { salesQuotesApi, type QuoteInput } from '@/lib/api/sales-quotes';
import { createDirectInvoice, type DirectInvoiceInput } from '@/lib/api/trade-documents';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { invoiceCosts, type InvoiceCostDraft } from '@/lib/trade-documents';
import type { InvoiceType } from '@/lib/trade-navigation';
import { orderDraftSubtotal, parseOrderDecimal, scaledTradeDecimal, tradeOrderPath } from '@/lib/trade-orders';
import { useFormSubmit, type FieldErrors } from './use-form-submit';
import { useResource } from './use-resource';
import { useTradeDocumentWarehouses } from './use-trade-documents';
import { useTradeDraftRequestKey, useTradeOrderOptions } from './use-trade-orders';

type Line = {
  asset: boolean;
  category: string;
  key: string;
  itemId: string;
  quantity: string;
  price: string;
  discount: string;
  priceRuleId: string | null;
};

function newLine(): Line {
  return { asset: false, category: '', key: crypto.randomUUID(), itemId: '', quantity: '1', price: '', discount: '', priceRuleId: null };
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

export function useInvoiceDraft(kind: InvoiceType, onBusy: (busy: boolean) => void, workspace?: {
  onSaved: (path: string, version: number) => void;
}) {
  const { company: { company_id: id, profile }, can } = useCompany();
  const router = useRouter();
  const toast = useToast();
  const quote = kind === 'quote';
  const prefix = (workspace ? 'assistant-' : '') + 'invoice-' + kind;
  const form = useInvoiceSubmit(prefix, onBusy);
  const options = useTradeOrderOptions();
  const canBuyAssets = kind === 'purchase' && profile === 'commercial'
    && can('asset_categories', 'view') && can('chart_of_accounts', 'view');
  const categories = useResource(canBuyAssets ? `asset-categories:${id}` : null,
    signal => fixedAssetsApi.categories(id, signal));
  const [date, setDate] = useState(journalDateInput);
  const [validUntil, setValidUntil] = useState(journalDateInput);
  const [party, setParty] = useState('');
  const [branch, setBranch] = useState('');
  const [warehouse, setWarehouse] = useState('');
  const [currency, setCurrency] = useState('');
  const [rate, setRate] = useState<FxRate | null>(null);
  const [lines, setLines] = useState<Line[]>(() => [newLine()]);
  const hasAssets = lines.some(line => line.asset);
  const needsWarehouse = !quote && lines.some(line => !line.asset);
  const warehouses = useTradeDocumentWarehouses(id, needsWarehouse && can('warehouses', 'view'));
  const [costs, setCosts] = useState<InvoiceCostDraft[]>([]);
  const requestKey = useTradeDraftRequestKey();
  const eligible = (warehouses.data ?? []).filter(row => !row.branch_id || !branch || row.branch_id === branch);
  const subtotal = lines.every(line => line.itemId && (!line.asset || line.category)
    && (!currency || parseOrderDecimal(line.price) !== parseOrderDecimal(line.discount || '0'))) ? orderDraftSubtotal(lines.map(line => ({
    quantity: line.quantity, unit_price_irr: line.price, unit_discount: line.discount,
  }))) : null;

  function clearPrices() {
    setLines(current => current.map(line => ({ ...line, priceRuleId: null })));
  }

  function update(key: string, changes: Partial<Line>) {
    const field = `lines.${lines.findIndex(line => line.key === key)}`;
    const fields: Record<string, string> = {
      asset: 'asset_category_id', category: 'asset_category_id',
      itemId: 'item_id', price: currency ? 'unit_price_currency' : 'unit_price_irr',
      quantity: 'quantity', discount: 'unit_discount', priceRuleId: 'price_rule_id',
    };
    const changed = Object.keys(changes).map(name => `${field}.${fields[name]}`);
    if ('asset' in changes) changed.push('warehouse_id', 'currency_code', 'costs', field + '.quantity');
    if ('price' in changes) changed.push(`${field}.unit_discount`);
    form.clearFieldErrors(changed);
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
    if (needsWarehouse && !eligible.some(row => row.id === warehouse)) errors.warehouse_id = 'انبار را انتخاب کنید.';
    if (currency && (!rate || rate.currency_code !== currency)) errors.rate_version = 'نسخه نرخ را انتخاب کنید.';
    if (hasAssets && currency) errors.currency_code = 'برای خرید دارایی، ارز فاکتور را ریال انتخاب کنید.';
    if (hasAssets && costs.length) errors.costs = 'هزینه‌های انبار را جداگانه ثبت کنید.';
    let assetCount = 0;
    const entries = lines.map((line, index) => {
      const quantity = parseOrderDecimal(line.quantity);
      const price = parseOrderDecimal(line.price);
      const discount = parseOrderDecimal(line.discount || '0');
      const field = `lines.${index}`;
      if (!line.itemId) errors[field + '.item_id'] = 'کالا را انتخاب کنید.';
      if (!quantity || quantity === '0') errors[field + '.quantity'] = 'مقدار مثبت وارد کنید.';
      if (line.asset) {
        if (!line.category) errors[field + '.asset_category_id'] = 'گروه دارایی را انتخاب کنید.';
        assetCount += Number(quantity);
        if (!Number.isInteger(Number(quantity)) || assetCount > 1000) {
          errors[field + '.quantity'] = 'تعداد دارایی باید صحیح و مجموع آن حداکثر ۱٬۰۰۰ باشد.';
        }
      }
      if (price === null || (currency && price === '0')) errors[field + (currency ? '.unit_price_currency' : '.unit_price_irr')] = 'قیمت معتبر با حداکثر ۶ رقم اعشار وارد کنید.';
      if (discount === null) errors[field + '.unit_discount'] = 'تخفیف معتبر وارد کنید.';
      if (price !== null && discount !== null) {
        const net = scaledTradeDecimal(price) - scaledTradeDecimal(discount);
        if (line.asset && quantity && (net < 1000000n || net * BigInt(quantity.split('.')[0]) % 1000000n)) {
          errors[field + '.unit_price_irr'] = 'بهای ردیف باید به ریال صحیح و برای هر واحد حداقل یک ریال باشد.';
        }
        if (net < 0n || (currency && net === 0n)) {
          errors[field + '.unit_discount'] = currency ? 'تخفیف باید کمتر از قیمت واحد باشد.' : 'تخفیف نمی‌تواند از قیمت واحد بیشتر باشد.';
        }
      }
      return { item_id: line.itemId, quantity: quantity ?? '', price: price ?? '', discount, rule: line.priceRuleId, category: line.asset ? line.category : '' };
    });
    const normalizedCosts = invoiceCosts(costs, errors, party);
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
      document_date: iso, branch_id: branch || null, counterparty_id: party, warehouse_id: needsWarehouse ? warehouse : null,
      lines: entries.map(line => ({
        item_id: line.item_id, quantity: line.quantity,
        ...(line.category ? { asset_category_id: line.category } : {}),
        ...(currency ? { unit_price_currency: line.price } : { unit_price_irr: line.price }),
        ...(kind === 'purchase' && line.discount && line.discount !== '0' ? { unit_discount: line.discount } : {}),
      })),
      ...(currency && rate ? { currency_code: currency, rate_effective_date: rate.effective_date,
        rate_version: rate.version, rate_irr: rate.rate_irr, rate_source: rate.source } : {}),
      ...(normalizedCosts.length ? { costs: normalizedCosts } : {}),
    };
    const saved = await form.submit(() => createDirectInvoice(id, kind, body, requestKey(body)));
    if (saved) {
      const path = `${tradeOrderPath(id, kind)}/${saved.order_id}/documents/invoice/${saved.invoice.id}`;
      if (workspace) workspace.onSaved(path, saved.invoice.version);
      else router.push(path);
    }
  }

  return {
    ...form, options, warehouses, eligible, prefix, date, validUntil, party, branch, warehouse,
    categories, canBuyAssets, needsWarehouse, hasAssets,
    currency, rate, lines, update, costs, setCosts, subtotal, save,
    copyInvoice(source: { party: string; branch: string; warehouse: string; lines: Pick<Line, 'itemId' | 'price' | 'quantity'>[] }) {
      form.clearErrors();
      setParty(source.party);
      setBranch(source.branch);
      setWarehouse(source.warehouse);
      setLines(source.lines.map(line => ({ ...newLine(), ...line })));
    },
    setValidUntil(value: string) { form.clearFieldErrors(['valid_until']); setValidUntil(value); },
    setRate(value: FxRate | null) { form.clearFieldErrors(['rate_version']); setRate(value); },
    changeDate(value: string) { form.clearFieldErrors(['document_date', 'rate_version']); setDate(value); setRate(null); clearPrices(); },
    changeParty(value: string) { form.clearFieldErrors(['counterparty_id']); setParty(value); clearPrices(); },
    changeBranch(value: string) { form.clearFieldErrors(['branch_id', 'warehouse_id']); setBranch(value); setWarehouse(''); clearPrices(); },
    changeWarehouse(value: string) {
      form.clearFieldErrors(['warehouse_id', 'branch_id']);
      setWarehouse(value);
      const selected = eligible.find(row => row.id === value);
      if (selected?.branch_id && !branch) setBranch(selected.branch_id);
    },
    changeCurrency(value: string) {
      form.clearErrors();
      setRate(null);
      setCurrency(value);
      setLines(current => current.map(line => ({ ...line, price: '', discount: '' })));
    },
    addLine() {
      setLines(current => [...current, newLine()]);
      window.setTimeout(() => document.getElementById(`${prefix}-lines.${lines.length}.item_id`)?.focus(), 0);
    },
    removeLine(key: string) {
      const index = lines.findIndex(line => line.key === key);
      form.clearErrors();
      setLines(current => current.filter(line => line.key !== key));
      window.setTimeout(() => document.getElementById(`${prefix}-lines.${Math.min(index, lines.length - 2)}.item_id`)?.focus(), 0);
    },
  };
}
