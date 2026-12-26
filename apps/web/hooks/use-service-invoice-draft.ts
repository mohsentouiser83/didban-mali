import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useCompany } from '@/components/workspace/company-access-provider';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import type { FxRate } from '@/lib/api/fx-rates';
import { masterApi } from '@/lib/api/master-data';
import { createServiceInvoice, type ServiceInvoiceInput } from '@/lib/api/trade-documents';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { orderDraftSubtotal, parseOrderDecimal, scaledTradeDecimal } from '@/lib/trade-orders';
import { useInvoiceSubmit } from './use-invoice-draft';
import { useResource } from './use-resource';
import { orderLineLimit, useTradeDraftRequestKey } from './use-trade-orders';

function emptyLine() {
  return { key: crypto.randomUUID(), item_id: '', account_id: '', quantity: '1', unit_price_irr: '' };
}

export function useServiceInvoiceDraft(onBusy: (busy: boolean) => void) {
  const { company: { company_id: id }, can, access } = useCompany();
  const router = useRouter();
  const [date, setDate] = useState(journalDateInput);
  const [currency, setCurrency] = useState('');
  const [rate, setRate] = useState<FxRate | null>(null);
  const [due, setDue] = useState('');
  const [supplier, setSupplier] = useState('');
  const [branch, setBranch] = useState('');
  const [reference, setReference] = useState('');
  const [basis, setBasis] = useState('');
  const [vat, setVat] = useState('');
  const [treatment, setTreatment] = useState('');
  const [lines, setLines] = useState(() => [emptyLine()]);
  const parties = useResource(`service-parties:${id}`, signal => masterApi.options(id, 'counterparty', signal));
  const services = useResource(`service-items:${id}`, signal => masterApi.options(id, 'service', signal));
  const accounts = useResource(`service-accounts:${id}`, signal => chartApi.accounts(id, { signal }));
  const roles = useResource(`service-roles:${id}`, signal => chartApi.roles(id, { signal }));
  const branches = useResource(can('branches', 'view') ? `service-branches:${id}` : null, signal => accessApi.listBranches(id, { signal }));
  const key = useTradeDraftRequestKey();
  const form = useInvoiceSubmit('service-invoice', onBusy);
  const branchRequired = access?.branch_scope === 'selected';
  const branchOptions = (branches.data ?? []).filter(row => row.is_active && (!branchRequired || access?.branch_ids.includes(row.id)));
  const allowedAccounts = (accounts.data ?? []).filter(row => row.is_active && row.level === 'subsidiary' && row.normal_balance === 'debit' && /^[1278]/.test(row.code) &&
    (!row.detail1?.required || row.detail1.type === 'counterparty') && (!row.detail2?.required || row.detail2.type === 'counterparty') &&
    !(roles.data ?? []).some(role => role.account_id === row.id && !['prepaid_expense', 'asset_under_construction'].includes(role.role)));
  const subtotal = lines.every(line => line.item_id && line.account_id && parseOrderDecimal(line.unit_price_irr) !== '0')
    ? orderDraftSubtotal(lines) : null;
  const priceField = currency ? 'unit_price_currency' : 'unit_price_irr';
  const vatField = currency ? 'expected_vat_original' : 'expected_vat_irr';
  const resources = [parties, services, accounts, roles, branches];

  function update(index: number, field: keyof Omit<ReturnType<typeof emptyLine>, 'key'>, value: string) {
    const name = field === 'unit_price_irr' ? priceField : field;
    form.clearFieldErrors([`lines.${index}.${name}`]);
    setLines(current => current.map((line, position) => position === index ? { ...line, [field]: value } : line));
  }

  async function save() {
    const documentDate = journalDateToIso(date);
    const dueDate = due.trim() ? journalDateToIso(due) : null;
    if (!documentDate) return form.reject({ document_date: 'تاریخ معتبر وارد کنید.' });
    if (!supplier) return form.reject({ supplier_id: 'تأمین‌کننده را انتخاب کنید.' });
    if (branchRequired && !branch) return form.reject({ branch_id: 'شعبه را انتخاب کنید.' });
    if (!reference.trim()) return form.reject({ invoice_reference: 'مرجع فاکتور را وارد کنید.' });
    if (due.trim() && !dueDate) return form.reject({ due_date: 'تاریخ سررسید معتبر وارد کنید.' });
    if (currency && (!rate || rate.currency_code !== currency)) return form.reject({ rate_version: 'نسخه نرخ را انتخاب کنید.' });
    const entries: ServiceInvoiceInput['lines'] = [];
    for (const [index, line] of lines.entries()) {
      const field = `lines.${index}`;
      const quantity = parseOrderDecimal(line.quantity);
      const price = parseOrderDecimal(line.unit_price_irr);
      if (!line.item_id) return form.reject({ [field + '.item_id']: 'خدمت را انتخاب کنید.' });
      if (!line.account_id) return form.reject({ [field + '.account_id']: 'حساب معین را انتخاب کنید.' });
      if (!quantity || quantity === '0') return form.reject({ [field + '.quantity']: 'مقدار مثبت وارد کنید.' });
      if (!price || price === '0') return form.reject({ [field + '.' + priceField]: 'قیمت مثبت وارد کنید.' });
      if (!currency && (scaledTradeDecimal(quantity) * scaledTradeDecimal(price)) % 10n ** 12n !== 0n) {
        return form.reject({ [field + '.' + priceField]: 'حاصل مقدار و قیمت باید به ریال کامل باشد.' });
      }
      entries.push({ item_id: line.item_id, account_id: line.account_id, quantity, [priceField]: price });
    }
    if (!treatment) return form.reject({ treatment: 'وضعیت ارزش افزوده را انتخاب کنید.' });
    const amount = treatment === 'none' ? null : parseOrderDecimal(vat, Boolean(currency));
    if (treatment !== 'none' && (!amount || amount === '0' || (!currency && amount.includes('.')))) {
      return form.reject({ [vatField]: 'مبلغ مالیات معتبر وارد کنید.' });
    }
    if (!basis.trim()) return form.reject({ vat_basis: 'مبنای مالیاتی را وارد کنید.' });
    const body: ServiceInvoiceInput = {
      document_date: documentDate, branch_id: branch || null, supplier_id: supplier, lines: entries,
      ...(currency && rate ? { currency_code: currency, rate_effective_date: rate.effective_date,
        rate_version: rate.version, rate_irr: rate.rate_irr, rate_source: rate.source } : {}),
      review: {
        version: null, invoice_reference: reference.trim(), due_date: dueDate, vat_basis: basis.trim(),
        no_vat_confirmed: treatment === 'none', [vatField]: amount,
        recoverable_vat_confirmed: treatment === 'recoverable', nonrecoverable_vat_confirmed: treatment === 'nonrecoverable',
      },
    };
    const result = await form.submit(() => createServiceInvoice(id, body, key(body)));
    if (result) router.push(`/companies/${id}/purchases/services/${result.order_id}/${result.posting.invoice_id}`);
  }

  return {
    ...form, date, currency, rate, due, supplier, branch, reference, basis, vat, treatment, lines, update, save,
    subtotal, vatField, branchRequired, branchOptions, allowedAccounts, parties: parties.data,
    services: services.data ?? [], loading: resources.some(resource => resource.loading),
    failure: resources.find(resource => resource.error),
    setRate(value: FxRate | null) { form.clearFieldErrors(['rate_version']); setRate(value); },
    setSupplier(value: string) { form.clearFieldErrors(['supplier_id']); setSupplier(value); },
    setBranch(value: string) { form.clearFieldErrors(['branch_id']); setBranch(value); },
    setReference(value: string) { form.clearFieldErrors(['invoice_reference']); setReference(value); },
    setDue(value: string) { form.clearFieldErrors(['due_date']); setDue(value); },
    setBasis(value: string) { form.clearFieldErrors(['vat_basis']); setBasis(value); },
    setVat(value: string) { form.clearFieldErrors(['expected_vat_irr', 'expected_vat_original']); setVat(value); },
    setTreatment(value: string) {
      form.clearFieldErrors(['treatment', 'expected_vat_irr', 'expected_vat_original']);
      setTreatment(value);
    },
    changeDate(value: string) { setDate(value); setRate(null); form.clearFieldErrors(['document_date', 'rate_version']); },
    changeCurrency(value: string) {
      setCurrency(value);
      setRate(null);
      setVat('');
      setLines(current => current.map(line => ({ ...line, unit_price_irr: '' })));
      form.clearErrors();
    },
    addLine() {
      if (lines.length >= orderLineLimit) return;
      setLines(current => [...current, emptyLine()]);
      window.setTimeout(() => document.getElementById(`service-invoice-lines.${lines.length}.item_id`)?.focus(), 0);
    },
    removeLine(index: number) {
      form.clearErrors();
      setLines(current => current.filter((_, position) => position !== index));
      window.setTimeout(() => document.getElementById(`service-invoice-lines.${Math.min(index, lines.length - 2)}.item_id`)?.focus(), 0);
    },
  };
}
