'use client';

import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';
import { UserRoundedIcon as UserIcon } from '@solar-icons/react/line-duotone/user-rounded';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { BankFeeField } from '@/components/treasury/bank-fee-field';
import { useTransferDraft } from '@/components/treasury/transfer-entry';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { ChoiceField } from '@/components/ui/choice-field';
import { Panel } from '@/components/ui/panel';
import { bankDetails, TreasurySummary } from '@/components/treasury/treasury-summary';
import { Dialog } from '@/components/ui/dialog';
import { DocumentEntryFields, DocumentEntryLayout, DocumentEntryLines, DocumentEntryRow } from '@/components/ui/document-entry';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useSettlementCommands } from '@/hooks/use-settlement-commands';
import { useSettlementDraft } from '@/hooks/use-settlement-draft';
import type { TreasuryCheck } from '@/lib/api/credit-instruments';
import { errorMessage } from '@/lib/api/messages';
import type { Direction, Settlement, SettlementDraft } from '@/lib/api/settlements';
import type { TreasuryTransfer } from '@/lib/api/treasury';
import { formatOrderQuantity } from '@/lib/trade-orders';
import { FxRateFields } from './fx-rate-fields';

type Props = {
  direction: Direction;
  choices?: Direction[];
  initialParty?: string;
  initialOrder?: string;
  initialBranch?: string | null;
  initialCurrency?: string | null;
  workspace?: { branch?: string; order?: string };
  initialCheck?: TreasuryCheck;
  onClose: () => void;
  onCreated?: (item: Settlement) => void;
  submitDraft?: (body: SettlementDraft) => Promise<void>;
  onTransfer?: (record: TreasuryTransfer) => void;
  embedded?: boolean;
};

export function CreateSettlement(props: Props) {
  const [active, setActive] = useState<Direction | 'transfer'>(props.direction);
  const [visited, setVisited] = useState<Direction[]>([props.direction]);
  const [busy, setBusy] = useState(false);
  const tabsId = useId();
  const previous = useRef(active);
  const transfer = useTransferDraft({ enabled: active === 'transfer', onCreated: props.onTransfer });
  const types = (props.choices ?? [props.direction])
    .map(value => ({ value, label: value === 'receipt' ? 'دریافت' : 'پرداخت' }));
  const options = props.onTransfer && !props.initialCheck
    ? [...types, { value: 'transfer' as const, label: 'انتقال وجه' }] : types;
  useLayoutEffect(() => {
    if (previous.current === active) return;
    previous.current = active;
    document.getElementById(`${tabsId}-tab-${active}`)?.focus({ preventScroll: true });
  }, [active, tabsId]);
  const tabs = options.length > 1 && <ViewTabs panelIdPrefix={tabsId} label="نوع سند" value={active}
    disabled={busy || transfer.busy} options={options} onChange={value => {
      if (value !== 'transfer' && !visited.includes(value)) setVisited(current => [...current, value]);
      setActive(value);
    }} />;
  return <>
    {visited.map(direction => <div key={direction} hidden={active !== direction} className="min-w-0">
      <SettlementForm {...props} direction={direction} tabs={active === direction && tabs} onBusy={setBusy}
        tabsId={options.length > 1 ? tabsId : undefined} />
    </div>)}
    {active === 'transfer' && <DocumentEntryLayout title="ثبت انتقال وجه" icon={<BankIcon size={24} />}
      tabs={tabs} onCancel={props.onClose} summaryLabel="خلاصهٔ انتقال" summary={transfer.summary}
      form={{ id: 'transfer-create', busy: transfer.busy, disabled: transfer.unavailable, submitLabel: 'ثبت اولیه',
        onSubmit: event => { event.preventDefault(); void transfer.save(); } }}>
      <Panel className="grid min-w-0 gap-3 @container" id={`${tabsId}-panel-transfer`} role="tabpanel"
        aria-labelledby={`${tabsId}-tab-transfer`}>
        {transfer.headerFields}
        {transfer.fields}
      </Panel>
    </DocumentEntryLayout>}
  </>;
}

function SettlementForm({ direction, initialCheck, initialParty, initialOrder, initialBranch, initialCurrency, workspace, onClose, submitDraft, onCreated, embedded, tabs, tabsId, onBusy }: Props & {
  tabs: ReactNode;
  tabsId?: string;
  onBusy: (value: boolean) => void;
}) {
  const draft = useSettlementDraft({ direction, initialCheck, initialParty, initialOrder, initialBranch, initialCurrency, onCreated, submitDraft, workspace });
  useSettlementCommands(draft, Boolean(workspace));
  const { fieldErrors, kind, currency, instrumentOptions } = draft;
  const busy = draft.busy;
  const receipt = direction === 'receipt';
  const title = submitDraft ? 'پاسخ به سؤال دستیار' : receipt ? 'ثبت دریافت' : 'ثبت پرداخت';
  const prefix = draft.prefix;
  const instrumentLabel = { cash_box: 'صندوق', bank_account: 'حساب بانکی', check: 'چک ثبت‌شده', payment_channel: 'کانال دریافت' }[kind];
  const disabled = draft.loading || Boolean(draft.failure) || !draft.methods.length || Boolean(draft.orders.error && draft.orderId);
  const methods = draft.methods;
  const submitLabel = submitDraft ? 'ارسال پاسخ' : 'ثبت اولیه';
  async function submit() {
    if (busy || disabled) return;
    onBusy(true);
    try { await draft.save(); } finally { onBusy(false); }
  }
  const summary = <TreasurySummary label={receipt ? 'مبلغ دریافت' : 'مبلغ پرداخت'} amount={draft.amountIrr}
    details={[
      ...(currency && draft.original ? [['مبلغ ارزی', `${formatOrderQuantity(draft.original)} ${currency}`] as const] : []),
      ...bankDetails(draft.amountIrr, draft.fee, direction),
    ]} />;
  const fields = <>
    <Panel className="@container" aria-label="مشخصات سند">
      <DocumentEntryFields className="@min-[38rem]:grid-cols-[10.5rem_minmax(0,2fr)_minmax(0,1fr)]">
        <TextField id={prefix + '-settlement_date'} label={receipt ? 'تاریخ دریافت' : 'تاریخ پرداخت'}
          icon={<CalendarBlankIcon size={18} />} calendar required value={draft.date}
          onChange={event => draft.changeDate(event.target.value)} error={fieldErrors.settlement_date} disabled={busy} />
        <SelectField id={prefix + '-counterparty_id'} label={receipt ? 'مشتری' : 'تأمین‌کننده'} required
          icon={<UserIcon size={18} />} placeholder="انتخاب طرف حساب" value={draft.party}
          options={draft.partyOptions.map(row => ({ value: row.id, label: `${row.name} · ${row.code}` }))}
          onChange={event => draft.changeParty(event.target.value)} error={fieldErrors.counterparty_id} disabled={busy || Boolean(initialCheck)} />
        <SelectField id={prefix + '-branch_id'} label="شعبه" required={draft.branchRequired}
          icon={<BuildingsIcon size={18} />} placeholder="انتخاب شعبه" value={draft.branch}
          options={[...(!draft.branchRequired ? [{ value: '', label: 'شعبه مرکزی' }] : []), ...draft.branchOptions]}
          onChange={event => draft.changeBranch(event.target.value)} error={fieldErrors.branch_id} disabled={busy || Boolean(initialCheck)} />
        <div className="min-w-0 @min-[38rem]:col-span-2">
          <TextField id={prefix + '-reference'} label="مرجع" icon={<FileTextIcon size={18} />} required maxLength={120}
            value={draft.reference} onChange={event => draft.changeReference(event.target.value)}
            error={fieldErrors.reference} disabled={busy} />
        </div>
        {kind !== 'check' && kind !== 'payment_channel' && <FxRateFields prefix={prefix} currency={currency} rate={draft.rate}
          setCurrency={draft.changeCurrency} setRate={draft.changeRate} date={draft.currentDate}
          rateField="settlement_rate_version" rateError={fieldErrors.settlement_rate_version} inSummary disabled={busy} />}
      </DocumentEntryFields>
    </Panel>
    <DocumentEntryLines id={prefix + '-lines'} title={initialCheck ? 'مشخصات چک' : 'روش تسویه'}
      before={!initialCheck && <ChoiceField label="روش تسویه" className="[&>legend]:sr-only" value={kind} options={methods}
        disabled={busy} onChange={draft.changeKind} />}>
      <DocumentEntryRow label="مشخصات تسویه" className={draft.showFee
        ? '@min-[38rem]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]'
        : '@min-[38rem]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]'}>
        <div className="col-span-full min-w-0 @min-[38rem]:col-span-1">
          <SelectField id={prefix + '-instrument_id'} label={instrumentLabel} icon={<WalletIcon size={18} />}
            required placeholder="انتخاب" value={draft.instrument} options={instrumentOptions} disabled={busy || draft.loading || Boolean(initialCheck)}
            onChange={event => draft.changeInstrument(event.target.value)} error={fieldErrors.instrument_id}
            hint={draft.loading ? 'در حال دریافت ابزارهای تسویه…' : instrumentOptions.length ? undefined : kind === 'check' ? 'چک متناسب با طرف حساب، شعبه و تاریخ در دسترس نیست.'
              : 'ابزار متناسب با شعبه و ارز در دسترس نیست.'} />
        </div>
        {currency ? <AmountField id={prefix + '-original_amount'} label={`مبلغ (${currency})`} required
          value={draft.original} onValueChange={draft.changeOriginal} error={fieldErrors.original_amount} disabled={busy} />
          : <AmountField id={prefix + '-amount_irr'} label="مبلغ (ریال)" required
            disabled={busy || kind === 'check'} value={draft.amount} onValueChange={draft.changeAmount} error={fieldErrors.amount_irr} />}
        {draft.showFee && <BankFeeField id={prefix + '-bank_fee_irr'} amount={draft.amount} fee={draft.fee}
          direction={direction} onChange={draft.changeFee} error={fieldErrors.bank_fee_irr ?? draft.feeError} disabled={busy} />}
        {(draft.orderOptions.length > 0 || draft.orderId) && <div className="col-span-full @min-[38rem]:col-span-2">
          <SelectField id={prefix + '-order'} label={receipt ? 'سفارش فروش' : 'سفارش خرید'} value={draft.orderId}
            options={[{ value: '', label: 'بدون سفارش' }, ...draft.orderOptions]} onChange={event => draft.changeOrder(event.target.value)}
            error={fieldErrors.order} disabled={busy} />
        </div>}
      </DocumentEntryRow>
    </DocumentEntryLines>
    {draft.orders.error ? <FormMessage>{errorMessage(draft.orders.error)}</FormMessage> : null}
    <FormMessage>{draft.formError}</FormMessage>
  </>;
  const content = draft.loadingHeader ? <SkeletonRows /> : draft.failure
    ? <ErrorState message={errorMessage(draft.failure.error)} action={<Button onClick={draft.failure.reload}>تلاش مجدد</Button>} />
    : !methods.length ? <ErrorState message="برای ثبت سند، دسترسی به یک ابزار تسویه لازم است." /> : fields;
  if (embedded || submitDraft) {
    return <Dialog open title={title} placement={submitDraft ? 'center' : 'end'} size="lg"
      onClose={() => { if (!busy) onClose(); }}
      headerActions={<><Button variant="cancel" disabled={busy} onClick={onClose}>انصراف</Button>
        <Button busy={busy} disabled={disabled} onClick={submit}>{submitLabel}</Button></>}>
      <DocumentEntryLayout embedded summaryLabel="خلاصهٔ سند" summary={summary}>{content}</DocumentEntryLayout>
    </Dialog>;
  }
  return <DocumentEntryLayout title={title} icon={<ReceiptIcon size={24} />} onCancel={onClose} tabs={tabs}
    summaryLabel="خلاصهٔ سند" summary={summary}
    form={{ id: prefix, busy, disabled, submitLabel, onSubmit: event => { event.preventDefault(); void submit(); } }}>
    {tabsId ? <div id={`${tabsId}-panel-${direction}`} role="tabpanel" aria-labelledby={`${tabsId}-tab-${direction}`}
      className="flex min-w-0 flex-col gap-3">{content}</div> : content}
  </DocumentEntryLayout>;
}
