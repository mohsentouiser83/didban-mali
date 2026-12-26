import { useState } from 'react';
import { useCompany } from '@/components/workspace/company-access-provider';
import { bankFeeError } from '@/components/treasury/bank-fee-field';
import { accessApi } from '@/lib/api/access';
import type { TreasuryCheck } from '@/lib/api/credit-instruments';
import type { FxRate } from '@/lib/api/fx-rates';
import { masterApi } from '@/lib/api/master-data';
import { settlementsApi, type Direction, type Settlement, type SettlementDraft, type SettlementInstrumentKind } from '@/lib/api/settlements';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { positiveRials, settlementRials } from '@/lib/settlement-amounts';
import { formatOrderAmount, parseOrderDecimal } from '@/lib/trade-orders';
import { useFormSubmit, type FieldErrors } from './use-form-submit';
import { useResource } from './use-resource';
import { usePartyOrders, useTradeDraftRequestKey } from './use-trade-orders';

type Props = {
  direction: Direction;
  initialParty?: string;
  initialOrder?: string;
  initialBranch?: string | null;
  initialCurrency?: string | null;
  workspace?: { branch?: string; order?: string };
  initialCheck?: TreasuryCheck;
  onCreated?: (item: Settlement) => void;
  submitDraft?: (body: SettlementDraft) => Promise<void>;
};

export function useSettlementDraft({ direction, initialParty, initialOrder, initialBranch, initialCurrency, initialCheck, onCreated, submitDraft, workspace }: Props) {
  const { company: { company_id: id }, can, access } = useCompany();
  const [date, setDate] = useState(() => {
    const today = journalDateInput();
    return initialCheck && initialCheck.instrument_date > (journalDateToIso(today) ?? '')
      ? journalDateInput(initialCheck.instrument_date) : today;
  });
  const [party, setParty] = useState(initialCheck?.counterparty_id ?? initialParty ?? '');
  const [selectedBranch, setBranch] = useState<string | undefined>(initialCheck ? initialCheck.branch_id ?? '' : initialBranch !== undefined ? initialBranch ?? '' : workspace?.branch);
  const [orderId, setOrderId] = useState(workspace?.order ?? initialOrder ?? '');
  const [instrument, setInstrument] = useState(initialCheck?.id ?? '');
  const [amount, setAmount] = useState(initialCheck?.amount_irr ?? '');
  const [fee, setFee] = useState('');
  const [reference, setReference] = useState(initialCheck?.reference ?? '');
  const [currency, setCurrency] = useState(initialCurrency ?? '');
  const [rate, setRate] = useState<FxRate | null>(null);
  const [original, setOriginal] = useState('');
  const prefix = `${workspace ? "assistant-" : ""}settlement-create-${direction}`;
  const form = useFormSubmit(prefix, {
    instrument_kind: 'instrument_id', purchase_order_id: 'order', sales_order_id: 'order', settlement_rate_irr: 'settlement_rate_version',
    settlement_rate_source: 'settlement_rate_version', settlement_rate_effective_date: 'settlement_rate_version',
  });
  const requestKey = useTradeDraftRequestKey();
  const currentDate = journalDateToIso(date);
  const branchRequired = access?.branch_scope === 'selected';
  const treasuryAllowed = can('treasury', 'view') && can('treasury', 'create');
  const checkAllowed = treasuryAllowed && can('checks', 'view');
  const channelAllowed = treasuryAllowed && can('payment_channels', 'view') && direction === 'receipt';
  const methods: { value: SettlementInstrumentKind; label: string }[] = [];
  if (can('cashboxes', 'view')) methods.push({ value: 'cash_box', label: 'صندوق' });
  if (can('bank_accounts', 'view')) methods.push({ value: 'bank_account', label: 'بانک' });
  if (!currency && checkAllowed) methods.push({ value: 'check', label: 'چک' });
  if (!currency && channelAllowed) methods.push({ value: 'payment_channel', label: 'کانال دریافت' });
  const [kind, setKind] = useState<SettlementInstrumentKind>(initialCheck ? 'check' : methods[0]?.value ?? 'cash_box');
  const masterKind = kind === 'cash_box' || kind === 'bank_account' ? kind : null;
  const parties = useResource(can('counterparties', 'view') ? `settlement-parties:${id}` : null,
    signal => masterApi.list(id, 'counterparty', signal));
  const branches = useResource(can('branches', 'view') ? `settlement-branches:${id}` : null,
    signal => accessApi.listBranches(id, { signal }));
  const instruments = useResource(masterKind && methods.some(method => method.value === kind) ? `settlement-instruments:${id}:${kind}` : null,
    signal => masterApi.list(id, masterKind!, signal));
  const checks = useResource(kind === 'check' && checkAllowed && !initialCheck ? `settlement-checks:${id}:${direction}` : null,
    signal => settlementsApi.checks(id, direction, signal));
  const channels = useResource(kind === 'payment_channel' && channelAllowed ? `settlement-channels:${id}` : null,
    signal => settlementsApi.channels(id, signal));
  const orders = usePartyOrders(direction === 'receipt' ? 'sale' : 'purchase', masterKind ? party : '');
  const branchOptions = (branches.data ?? []).filter(row => row.is_active && (!branchRequired || access.branch_ids.includes(row.id)))
    .map(row => ({ value: row.id, label: row.name }));
  const activeParties = (parties.data ?? []).filter(row => row.is_active);
  const branch = selectedBranch ?? activeParties.find(row => row.id === party)?.branch_id ?? '';
  const partyOptions = activeParties.filter(row => !row.branch_id || !branch || row.branch_id === branch);
  const chosenParty = partyOptions.find(row => row.id === party);
  const orderOptions = (masterKind ? orders.data ?? [] : []).filter(row => row.branch_id === (branch || null) && currentDate && row.order_date <= currentDate)
    .map(row => ({ value: row.id, label: `${row.number ?? row.id.slice(0, 8)} · ${formatDate(row.order_date)} · ${formatOrderAmount(row.subtotal_irr)}` }));
  const eligibleChecks = (initialCheck ? [initialCheck] : checks.data ?? []).filter(row =>
    row.status === 'registered' && row.direction === direction && row.counterparty_id === party &&
    row.branch_id === (branch || null) && currentDate && row.instrument_date <= currentDate);
  const instrumentOptions = kind === 'check'
    ? eligibleChecks.map(row => ({ value: row.id, label: `${row.reference} · ${formatOrderAmount(row.amount_irr)}` }))
    : kind === 'payment_channel'
      ? (channels.data ?? []).filter(row => row.branch_id === (branch || null)).map(row => ({ value: row.id, label: row.name }))
      : (instruments.data ?? []).filter(row => row.is_active && row.currency_code === (currency || 'IRR') && (!row.branch_id || row.branch_id === (branch || null)))
        .map(row => ({ value: row.id, label: `${row.name} · ${row.code}` }));
  const showFee = kind === 'bank_account' && !currency;
  const originalAmount = currency ? parseOrderDecimal(original, true) : null;
  const amountIrr = currency ? settlementRials(original, rate?.rate_irr ?? '') : positiveRials(amount) ? amount : null;
  const feeError = showFee ? bankFeeError(amount, fee, direction) : undefined;
  const resources = [parties, branches, instruments, checks, channels];
  const failure = resources.find(resource => resource.error);
  const loading = resources.some(resource => resource.loading) || Boolean(orderId && orders.loading);
  const loadingHeader = parties.loading || branches.loading;

  function clearInstrument() {
    setInstrument('');
    if (kind === 'check') {
      setAmount('');
      if (eligibleChecks.some(row => row.id === instrument && row.reference === reference)) setReference('');
    }
    setFee('');
  }

  function changeKind(value: SettlementInstrumentKind) {
    if (kind === value) return;
    clearInstrument();
    if (value === 'check') setAmount('');
    if (value === 'check' || value === 'payment_channel') setOrderId('');
    setKind(value);
    form.clearErrors();
  }

  async function save() {
    const errors: FieldErrors = {};
    if (!currentDate) errors.settlement_date = 'تاریخ معتبر وارد کنید.';
    if (!chosenParty || (chosenParty.branch_id && chosenParty.branch_id !== branch)) errors.counterparty_id = 'طرف حساب را انتخاب کنید.';
    if (branchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    else if (branch && can('branches', 'view') && !branchOptions.some(row => row.value === branch)) errors.branch_id = 'شعبهٔ فعال و مجاز را انتخاب کنید.';
    if (!reference.trim()) errors.reference = 'مرجع را وارد کنید.';
    if (orderId && !orderOptions.some(row => row.value === orderId)) errors.order = 'سفارش متناسب با طرف حساب، شعبه و تاریخ را انتخاب کنید.';
    if (currency && (!rate || rate.currency_code !== currency || !currentDate || rate.effective_date > currentDate)) errors.settlement_rate_version = 'نسخهٔ نرخ را انتخاب کنید.';
    if (!instrumentOptions.some(row => row.value === instrument)) {
      errors.instrument_id = kind === 'check' ? 'چک ثبت‌شده و تاریخ آن را بررسی کنید.' : 'ابزار متناسب با شعبه و ارز را انتخاب کنید.';
    }
    if (kind === 'check' && !eligibleChecks.some(row => row.id === instrument && row.amount_irr === amount)) {
      errors.instrument_id = 'چک ثبت‌شده و مبلغ آن را بررسی کنید.';
    }
    if (currency) {
      if (!originalAmount || originalAmount === '0') errors.original_amount = 'مبلغ مثبت با حداکثر ۱۰ رقم اعشار وارد کنید.';
      else if (rate && !amountIrr) errors.original_amount = 'معادل مبلغ با این نرخ باید عدد صحیح ریالی با حداکثر ۲۴ رقم باشد.';
    } else if (kind !== 'check' && !amountIrr) {
      errors.amount_irr = 'مبلغ مثبت ریالی بدون اعشار وارد کنید.';
    }
    if (feeError) errors.bank_fee_irr = feeError;
    if (Object.keys(errors).length || !currentDate || !amountIrr) return form.reject(errors);
    const body: SettlementDraft = {
      settlement_date: currentDate, branch_id: branch || null, counterparty_id: party, reference: reference.trim(),
      instrument_kind: kind, instrument_id: instrument, amount_irr: amountIrr,
      ...(orderId ? (direction === 'receipt' ? { sales_order_id: orderId } : { purchase_order_id: orderId }) : {}),
      ...(showFee && fee ? { bank_fee_irr: fee } : {}),
      ...(currency && rate ? {
        currency_code: currency, original_amount: originalAmount, settlement_rate_effective_date: rate.effective_date,
        settlement_rate_version: rate.version, settlement_rate_irr: rate.rate_irr, settlement_rate_source: rate.source,
      } : {}),
    };
    if (submitDraft) {
      await form.submit(() => submitDraft(body));
      return;
    }
    const saved = await form.submit(() => settlementsApi.create(id, direction, body, requestKey({ direction, body })));
    if (saved) onCreated?.(saved);
  }

  return {
    ...form, prefix, date, currentDate, party, branch, orderId, kind, instrument, amount, fee, reference, currency, rate, original,
    amountIrr, showFee, feeError, methods, branchRequired, branchOptions, partyOptions, orderOptions, instrumentOptions,
    loading, loadingHeader, failure, orders, changeKind, save,
    changeDate(value: string) {
      setDate(value);
      setRate(null);
      if (orderId && !orders.data?.some(row => row.id === orderId && row.order_date <= (journalDateToIso(value) ?? ''))) setOrderId('');
      if (!initialCheck && kind === 'check') clearInstrument();
      form.clearFieldErrors(['settlement_date', 'order', 'settlement_rate_version', 'instrument_id']);
    },
    changeParty(value: string) {
      const selected = partyOptions.find(row => row.id === value);
      setParty(value);
      setOrderId('');
      if (selected?.branch_id) setBranch(selected.branch_id);
      if (kind === 'check' || selected?.branch_id && selected.branch_id !== branch) clearInstrument();
      form.clearFieldErrors(['counterparty_id', 'branch_id', 'order', 'instrument_id']);
    },
    changeBranch(value: string) {
      setBranch(value);
      if (chosenParty?.branch_id && chosenParty.branch_id !== value) setParty('');
      setOrderId('');
      clearInstrument();
      form.clearFieldErrors(['branch_id', 'instrument_id', 'order']);
    },
    changeCurrency(value: string) {
      setCurrency(value);
      setRate(null);
      setOriginal('');
      setAmount('');
      clearInstrument();
      form.clearErrors();
    },
    changeInstrument(value: string) {
      setInstrument(value);
      const check = eligibleChecks.find(row => row.id === value);
      if (kind === 'check') {
        setAmount(check?.amount_irr ?? '');
        if (!reference.trim() || eligibleChecks.some(row => row.id === instrument && row.reference === reference)) {
          setReference(check?.reference ?? '');
        }
      }
      form.clearFieldErrors(['instrument_id', 'amount_irr', 'reference']);
    },
    changeOrder(value: string) { setOrderId(value); form.clearFieldErrors(['order']); },
    changeRate(value: FxRate | null) { setRate(value); form.clearFieldErrors(['settlement_rate_version', 'original_amount']); },
    changeOriginal(value: string) { setOriginal(value); form.clearFieldErrors(['original_amount']); },
    changeReference(value: string) { setReference(value); form.clearFieldErrors(['reference']); },
    changeAmount(value: string) { setAmount(value); form.clearFieldErrors(['amount_irr', 'bank_fee_irr']); },
    changeFee(value: string) { setFee(value); form.clearFieldErrors(['bank_fee_irr']); },
  };
}
