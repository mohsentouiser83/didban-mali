'use client';
import { ChoiceField } from '@/components/ui/choice-field';

import type { FxRate } from '@/lib/api/fx-rates';
import { AdvanceApplicationsPanel } from './advance-applications-panel';
import { tradeOrdersApi } from '@/lib/api/trade-orders';
import { FxRateFields } from './fx-rate-fields';
import { ReceiptIcon } from '@phosphor-icons/react/dist/csr/Receipt';
import { useRouter, useSearchParams } from 'next/navigation';
import { useState } from 'react';
import { SectionTabs } from '@/components/ui/section-tabs';
import { BankFeeField, bankFeeError } from '@/components/treasury/bank-fee-field';
import { TransferRegister } from '@/components/treasury/treasury-view';
import { TransferCreateDialog, useTransferDraft } from '@/components/treasury/transfer-create-dialog';
import type { TreasuryTransfer } from '@/lib/api/treasury';
import { creditInstrumentsApi, type TreasuryCheck } from '@/lib/api/credit-instruments';
import { AmountField } from '@/components/ui/amount-field';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { accessApi } from '@/lib/api/access';
import { useSettlementRegister } from '@/hooks/use-settlement-registers';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { settlementsApi, type Direction, type Settlement, type SettlementInstrumentKind, type SettlementDraft } from '@/lib/api/settlements';
import { stageTwoApi } from '@/lib/api/stage-two';
import type { Journal } from '@/lib/api/journals';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

const statusLabels = { unprepared: 'ثبت اولیه', draft: 'پیش‌نویس سند', posted: 'ثبت قطعی', reversed: 'برگشت‌خورده' };
const money = (value: string | null | undefined) => value == null ? '—' : formatOrderAmount(value);

export function SettlementWorkspace({ direction: scope, initialCheckId, initialSettlementId, initialTransfers = false }: { initialTransfers?: boolean; direction?: Direction; initialCheckId?: string; initialSettlementId?: string }) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const params = useSearchParams();
  const tab = params.get('tab') ?? (initialTransfers ? 'transfers' : 'settlements');
  const [creating, setCreating] = useState(Boolean(initialCheckId));
  const [checkContext, setCheckContext] = useState(initialCheckId);
  const [dismissedInitial, setDismissedInitial] = useState(false);
  const [selected, setSelected] = useState<Settlement | null>(null);
  const { directions, list } = useSettlementRegister(scope);
  const direction = directions[0];
  const initialCheck = useResource(checkContext && creating && can('treasury','view') && can('treasury','create') && can('settlements','create') ? `settlement-check:${id}:${checkContext}` : null,
    (signal) => creditInstrumentsApi.check(id, checkContext!, signal));
  const active = selected ?? (!dismissedInitial && initialSettlementId ? list.data?.find((row) => row.id === initialSettlementId) : undefined);
  const showTransfers = !scope && can('treasury', 'view');
  const canTransfer = showTransfers && can('treasury', 'create');
  const canSettle = Boolean(direction) && can('settlements', 'create');
  const transferTab = showTransfers && (!direction || tab === 'transfers');
  if (!direction && !showTransfers) return <EmptyState title="به این فهرست دسترسی ندارید." />;
  const combined = directions.length === 2;
  const settlementTitle = combined ? 'اسناد دریافت و پرداخت' : direction === 'receipt' ? 'اسناد دریافت' : 'اسناد پرداخت';
  const title = !direction ? 'انتقال وجه' : showTransfers ? 'اسناد دریافت و پرداخت' : settlementTitle;
  const createLabel = showTransfers || combined ? 'ثبت سند' : direction === 'receipt' ? 'ثبت دریافت' : 'ثبت پرداخت';
  const refresh = (item: Settlement) => { setSelected(item); list.reload(); };
  function setTab(value: string) {
    if (value === tab) return;
    const url = new URL(window.location.href);
    url.searchParams.set('tab', value);
    window.history.replaceState(null, '', url);
  }
  const openTransfer = (record: TreasuryTransfer) => {
    setCreating(false);
    setTab('transfers');
    router.push(`/companies/${id}/treasury/transfers/${record.id}`);
  };
  const check = initialCheck.data;
  const validCheck = check?.direction === direction && check?.status === 'registered';

  return <>
    <PageHeader inlineActions icon={<ReceiptIcon size={24} />} title={title} actions={
      (canTransfer || canSettle) && <Button onClick={() => { setCheckContext(undefined); setCreating(true); }}>{createLabel}</Button>
    } />
    <SectionTabs label="اسناد" value={transferTab ? 'transfers' : 'settlements'} onChange={setTab} sections={[
      {
        value: 'settlements',
        label: settlementTitle,
        content: direction && <TableToolbarScope><Panel className="grid gap-3">
          {can('settlements', 'create') && <TableExchange>
            <WorkbookImportButton kind="settlement-drafts" title="ورود پیش‌نویس دریافت و پرداخت" label="ورود پیش‌نویس از اکسل" onConfirmed={list.reload} />
          </TableExchange>}
          {list.loading ? <SkeletonRows /> : list.error ? <ErrorState message={errorMessage(list.error)}
            action={<Button onClick={list.reload}>تلاش مجدد</Button>} /> : <Table stickyFirstColumn caption={settlementTitle}
            emptyContent={<EmptyState icon={<ReceiptIcon size={40} />}
              title={combined ? 'سندی ثبت نشده است' : direction === 'receipt' ? 'دریافتی ثبت نشده است' : 'پرداختی ثبت نشده است'} />}>
            <THead><tr>
              <TH>طرف حساب</TH><TH type="options">نوع سند</TH><TH>تاریخ</TH><TH>مبلغ</TH><TH>کارمزد بانکی</TH>
              <TH>روش</TH><TH>وضعیت</TH><TH>سند</TH>
            </tr></THead>
            <tbody>{list.data?.map(item => <TR key={`${item.direction}:${item.id}`} detail={() => setSelected(item)}>
              <TD><TableDataButton onClick={() => setSelected(item)}>{item.counterparty_name}</TableDataButton></TD>
              <TD>{item.direction === 'receipt' ? 'دریافت' : 'پرداخت'}</TD>
              <TD>{formatDate(item.settlement_date)}</TD>
              <TD>{money(item.amount_irr)}</TD>
              <TD>{money(item.bank_fee_irr)}</TD>
              <TD>{item.instrument_name}</TD>
              <TD><Badge tone={item.status === 'posted' ? 'success' : 'neutral'}>{statusLabels[item.status]}</Badge></TD>
              <TD><bdi dir="ltr">{item.number ?? item.journal_number ?? '—'}</bdi></TD>
            </TR>)}</tbody>
          </Table>}
        </Panel></TableToolbarScope>,
      },
      { value: 'transfers', label: 'انتقال وجه', content: showTransfers && <TransferRegister /> },
    ]} />
    {creating && initialCheck.loading ? <Panel><SkeletonRows rows={2}/></Panel> : null}
    {creating && initialCheck.error ? <ErrorState message={errorMessage(initialCheck.error)} action={<Button onClick={() => setCreating(false)}>بستن</Button>}/> : null}
    {creating && checkContext && !initialCheck.loading && !initialCheck.error && !validCheck ?
      <ErrorState message="چک برای این دریافت یا پرداخت در دسترس نیست." action={<Button onClick={() => {setCheckContext(undefined);setCreating(false);}}>بستن</Button>}/> : null}
    <DialogPresence>
      {creating && canTransfer && !canSettle
        ? <TransferCreateDialog onClose={() => setCreating(false)} onCreated={openTransfer} />
        : canSettle && creating && !initialCheck.loading && !initialCheck.error && (!checkContext || validCheck) &&
        <CreateSettlement key={directions.join()} direction={direction} choices={directions} initialCheck={check}
          onTransfer={canTransfer ? openTransfer : undefined} initialTransfer={transferTab && canTransfer}
          onClose={() => setCreating(false)} onCreated={item => { setCreating(false); setTab('settlements'); setDismissedInitial(true); refresh(item); }} />}
    </DialogPresence>
    <DialogPresence>
      {active && directions.includes(active.direction) && <SettlementDetails key={`${active.direction}:${active.id}`} item={active}
        onClose={() => { setSelected(null); setDismissedInitial(true); }} onUpdated={refresh} />}
    </DialogPresence>
  </>;
}

export function CreateSettlement({ direction: initialDirection, choices, initialParty, initialCheck, onClose, onCreated, submitDraft, onTransfer, initialTransfer }: {
  direction: Direction;
  choices?: Direction[];
  onTransfer?: (record: TreasuryTransfer) => void;
  initialTransfer?: boolean;
  initialParty?: string;
  initialCheck?: TreasuryCheck;
  onClose: () => void;
  onCreated?: (item: Settlement) => void;
  submitDraft?: (body: SettlementDraft) => Promise<void>;
}) {
  const [direction, setDirection] = useState(initialDirection);
  const [transferring, setTransferring] = useState(Boolean(initialTransfer));
  const transfer = useTransferDraft({ enabled: Boolean(onTransfer), onCreated: onTransfer });
  const { company: { company_id: id }, can, access } = useCompany();
  const [date, setDate] = useState(() => {const today=journalDateInput();return initialCheck && initialCheck.instrument_date > (journalDateToIso(today)??'') ? journalDateInput(initialCheck.instrument_date) : today;});
  const [party, setParty] = useState(initialCheck?.counterparty_id ?? initialParty ?? '');
  const [orderId,setOrderId]=useState('');
  const orders=useResource(party&&can(direction==='receipt'?'sales':'purchasing','view')?`advance-orders:${id}:${direction}:${party}`:null,(signal)=>tradeOrdersApi.list(id,direction==='receipt'?'sale':'purchase',100,0,signal));
  const [branch, setBranch] = useState(initialCheck?.branch_id ?? '');
  const [kind, setKind] = useState<SettlementInstrumentKind>(initialCheck ? 'check' : 'cash_box');
  const [instrument, setInstrument] = useState(initialCheck?.id ?? '');
  const [amount, setAmount] = useState(initialCheck?.amount_irr ?? '');
  const [fee, setFee] = useState('');
  const [reference, setReference] = useState(initialCheck?.reference ?? '');
  const [currency,setCurrency]=useState(''); const [rate,setRate]=useState<FxRate|null>(null); const [original,setOriginal]=useState('');
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('settlement-create');
  const requestKey = useTradeDraftRequestKey();
  const parties = useResource(can('counterparties','view') ? `settlement-parties:${id}` : null, (signal) => masterApi.list(id, 'counterparty', signal));
  const branches = useResource(can('branches','view') ? `settlement-branches:${id}` : null, (signal) => accessApi.listBranches(id,{signal}));
  const treasuryAllowed=can('treasury','view')&&can('treasury','create');
  const masterKind=kind==='cash_box'||kind==='bank_account'?kind:null;
  const instruments = useResource(masterKind&&can(masterKind === 'cash_box' ? 'cashboxes' : 'bank_accounts','view') ? `settlement-instruments:${id}:${kind}` : null, (signal) => masterApi.list(id, masterKind!, signal));
  const channelAllowed=treasuryAllowed&&can('payment_channels','view');
  const checks=useResource(kind==='check'&&treasuryAllowed?`settlement-checks:${id}:${direction}`:null,(signal)=>settlementsApi.checks(id,direction,signal));
  const channels=useResource(kind==='payment_channel'&&channelAllowed?`settlement-channels:${id}`:null,(signal)=>settlementsApi.channels(id,signal));
  const currentDate=journalDateToIso(date);
  const eligibleChecks=(checks.data??[]).filter(row=>row.status==='registered'&&row.counterparty_id===party&&row.branch_id===(branch||null)&&currentDate&&row.instrument_date<=currentDate);
  const instrumentOptions=kind==='check'?eligibleChecks.map(row=>({value:row.id,label:`${row.reference} · ${money(row.amount_irr)}`})):kind==='payment_channel'?(channels.data??[]).filter(row=>row.branch_id===(branch||null)).map(row=>({value:row.id,label:row.name})):(instruments.data??[]).filter(row=>row.is_active&&row.currency_code===(currency||'IRR')&&(!row.branch_id||!branch||row.branch_id===branch)).map(row=>({value:row.id,label:row.name}));
  const branchRequired = access?.branch_scope === 'selected';
  const showFee = kind === 'bank_account' && !currency;

  async function save() {
    const iso = journalDateToIso(date);
    const feeError = showFee && bankFeeError(amount, fee, direction);
    const invalidAmount = !/^\d{1,24}$/.test(amount) || BigInt(amount) <= 0n;
    if (!iso || !party || !instrument || invalidAmount || feeError || !reference.trim() || (branchRequired && !branch)) {
      return reject({ ...(!iso ? { settlement_date: 'تاریخ معتبر وارد کنید.' } : {}), ...(!party ? { counterparty_id: 'طرف حساب را انتخاب کنید.' } : {}),
        ...(!instrument ? { instrument_id: 'روش پرداخت را انتخاب کنید.' } : {}), ...(invalidAmount ? { amount_irr: 'مبلغ مثبت ریالی وارد کنید.' } : {}),
        ...(feeError ? { bank_fee_irr: feeError } : {}),
        ...(!reference.trim() ? { reference: 'مرجع را وارد کنید.' } : {}), ...(branchRequired && !branch ? { branch_id: 'شعبه را انتخاب کنید.' } : {}) });
    }
    if(kind==='check'&&!eligibleChecks.some(row=>row.id===instrument&&row.amount_irr===amount))return reject({instrument_id:'چک ثبت‌شده و مبلغ آن را بررسی کنید.'});
    const originalAmount=currency?parseOrderDecimal(original,true):null;
    if(currency&&(!rate||!originalAmount||originalAmount==='0'))return reject({original_amount:'مبلغ ارز و نسخه نرخ را مشخص کنید.'});
    const body: SettlementDraft = { settlement_date: iso, branch_id: branch || null, counterparty_id: party, ...(orderId?(direction==='receipt'?{sales_order_id:orderId}:{purchase_order_id:orderId}):{}), instrument_kind: kind, instrument_id: instrument, amount_irr: amount,
      ...(showFee && fee ? { bank_fee_irr: fee } : {}), reference: reference.trim(), ...(currency&&rate?{currency_code:currency,original_amount:originalAmount,settlement_rate_effective_date:rate.effective_date,settlement_rate_version:rate.version,settlement_rate_irr:rate.rate_irr,settlement_rate_source:rate.source}:{}) };
    if (submitDraft) {
      await submit(() => submitDraft(body));
      return;
    }
    const item = await submit(() => settlementsApi.create(id, direction, body, requestKey({ direction, body })));
    if (item) onCreated?.(item);
  }

  function changeDirection(next: Direction) {
    setDirection(next);
    setOrderId('');
    if (kind === 'check' || kind === 'payment_channel') {
      setInstrument('');
      if (kind === 'check') setAmount('');
      if (kind === 'payment_channel') setKind('cash_box');
    }
    clearErrors();
  }

  const types = [
    ...(choices ?? [initialDirection]).map(value => ({ value, label: value === 'receipt' ? 'دریافت' : 'پرداخت' })),
    ...(onTransfer ? [{ value: 'transfer' as const, label: 'انتقال وجه' }] : []),
  ];
  const isTransfer = transferring && Boolean(onTransfer);
  const title = submitDraft ? 'پاسخ به سؤال دستیار' : isTransfer ? 'ثبت انتقال وجه'
    : direction === 'receipt' ? 'ثبت اولیه دریافت' : 'ثبت اولیه پرداخت';

  return <Dialog open title={title} placement={submitDraft ? 'center' : 'end'}
    onClose={() => { if (!busy && !transfer.busy) onClose(); }}
    footer={isTransfer ? transfer.submitButton : <Button busy={busy} busyLabel="در حال ثبت" onClick={save}>ثبت اولیه</Button>}>
    <div className="flex flex-col gap-4">
      {types.length > 1 && <ViewTabs label="نوع سند" value={isTransfer ? 'transfer' : direction} disabled={busy || transfer.busy}
        options={types} onChange={next => {
          setTransferring(next === 'transfer');
          if (next !== 'transfer' && next !== direction) changeDirection(next);
        }} />}
      {isTransfer ? transfer.fields : <>
        <TextField id="settlement-create-settlement_date" label="تاریخ (شمسی)" calendar required value={date} onChange={(e) => {setDate(e.target.value);setRate(null);}} error={fieldErrors.settlement_date} />
        <SelectField id="settlement-create-counterparty_id" label="طرف حساب" required placeholder="انتخاب طرف حساب" value={party} options={(parties.data ?? []).filter((x) => x.is_active).map((x) => ({ value: x.id, label: x.name }))} onChange={(e) => {setParty(e.target.value);setOrderId('');if(kind==='check')setInstrument('');}} error={fieldErrors.counterparty_id} />
        {party&&orders.data?.some((row)=>row.counterparty_id===party)?<SelectField id="settlement-create-order" label={direction === 'receipt' ? 'سفارش فروش' : 'سفارش خرید'} value={orderId} options={[{value:'',label:'بدون سفارش'},...orders.data.filter((row)=>row.counterparty_id===party).map((row)=>({value:row.id,label:`${formatDate(row.order_date)} · ${money(row.subtotal_irr)}`}))]} onChange={(e)=>setOrderId(e.target.value)}/>:null}
        <SelectField id="settlement-create-branch_id" label="شعبه" required={branchRequired} value={branch} options={[{ value: '', label: 'بدون تخصیص' }, ...(branches.data ?? []).filter((x) => x.is_active && (!branchRequired || access.branch_ids.includes(x.id))).map((x) => ({ value: x.id, label: x.name }))]} onChange={(e) => { setBranch(e.target.value); setInstrument(''); }} error={fieldErrors.branch_id} />
        <ChoiceField label="روش تسویه" value={kind} options={[{value:"cash_box",label:"صندوق"},{value:"bank_account",label:"بانک"},...(!currency&&treasuryAllowed?[{value:"check",label:"چک"},...(direction==="receipt"&&channelAllowed?[{value:"payment_channel",label:"کانال دریافت"}]:[])]:[])]} onChange={value=>{setKind(value as typeof kind);setInstrument("");}}/>
        <FxRateFields prefix="settlement-create" currency={currency} rate={rate} setCurrency={(value)=>{setCurrency(value);setInstrument('');if(value&&(kind==='check'||kind==='payment_channel'))setKind('cash_box');}} setRate={setRate} date={journalDateToIso(date)}/>
        {currency?<TextField id="settlement-create-original_amount" label={`مبلغ اصلی (${currency})`} required value={original} onChange={(event)=>setOriginal(event.target.value)} error={fieldErrors.original_amount}/>:null}
        <SelectField id="settlement-create-instrument_id" label={kind==='check'?'چک ثبت‌شده':kind==='payment_channel'?'کانال دریافت':'صندوق یا حساب'} required placeholder="انتخاب" value={instrument} options={instrumentOptions} onChange={(e)=>{setInstrument(e.target.value);const check=eligibleChecks.find(row=>row.id===e.target.value);if(check)setAmount(check.amount_irr);}} error={fieldErrors.instrument_id}/>
        {kind==='check'&&checks.error?<FormMessage>{errorMessage(checks.error)}</FormMessage>:null}
        {kind==='payment_channel'&&channels.error?<FormMessage>{errorMessage(channels.error)}</FormMessage>:null}
        <AmountField id="settlement-create-amount_irr" label="مبلغ (ریال)" required disabled={kind==='check'&&Boolean(instrument)} value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr} />
        {showFee && <BankFeeField id="settlement-create-bank_fee_irr" amount={amount} fee={fee}
          direction={direction} onChange={setFee} error={fieldErrors.bank_fee_irr} />}
        <TextField id="settlement-create-reference" label="مرجع" required value={reference} onChange={(e) => setReference(e.target.value)} error={fieldErrors.reference} />
        <FormMessage>{formError}</FormMessage>
      </>}
    </div>
  </Dialog>;
}

function SettlementDetails({ item, onClose, onUpdated }: { item: Settlement; onClose: () => void; onUpdated: (item: Settlement) => void }) {
  const { company: { company_id: id }, can } = useCompany();
  const toast = useToast();
  const [evidence, setEvidence] = useState(item.evidence ?? '');
  const [allocations, setAllocations] = useState<Record<string, string>>(Object.fromEntries(item.allocations.map((x) => [x.invoice_id, x.amount_irr])));
  const [originalAllocations,setOriginalAllocations]=useState<Record<string,string>>(Object.fromEntries(item.allocations.map((row)=>[row.invoice_id,row.original_amount??''])));
  const [reverse, setReverse] = useState(false);
  const [reason, setReason] = useState('');
  const [date, setDate] = useState(journalDateInput);
  const [reversal, setReversal] = useState<Journal | null>(null);
  const requestKey = useTradeDraftRequestKey();
  const query = new URLSearchParams({ as_of: item.settlement_date, counterparty_id: item.counterparty_id });
  const openItems = useResource(item.status === 'unprepared' || item.status === 'draft' ? `settlement-items:${id}:${item.id}:${item.version}` : null,
    (signal) => stageTwoApi.openItems(id, item.direction, query, signal));
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('settlement-review');
  const canPrepare = can('settlements','create') && can('journals','create') && (item.status === 'unprepared' || item.status === 'draft');
  const canPost = can('settlements','approve') && can('journals','approve') && can('journals','post');
  const savedAllocations = new Map(item.allocations.map((entry) => [entry.invoice_id, entry.amount_irr]));
  const allocationChanged = Object.entries(allocations).some(([invoice, amount]) => (amount || '0') !== (savedAllocations.get(invoice) ?? '0'));
  const reviewDirty = evidence.trim() !== (item.evidence ?? '') || allocationChanged || Object.entries(originalAllocations).some(([invoice,value])=>value!==(item.allocations.find((row)=>row.invoice_id===invoice)?.original_amount??''));

  async function prepare() {
    if (!evidence.trim() || Object.values(allocations).some((amount) => amount && !/^\d+$/.test(amount)) || (item.currency_code && Object.values(originalAllocations).some((amount)=>amount&&parseOrderDecimal(amount,true)===null))) return reject({ evidence: 'مدرک و مبالغ تخصیص را بررسی کنید.' });
    const result = await submit(() => settlementsApi.prepare(id,item.direction,item.id,{ version: item.version, evidence: evidence.trim(),
      allocations: Object.entries(allocations).filter(([,amount]) => !!amount && BigInt(amount) > 0n).map(([invoice_id,amount_irr]) => ({ invoice_id, amount_irr, ...(item.currency_code?{original_amount:parseOrderDecimal(originalAllocations[invoice_id]??'',true)}: {}) })) }));
    if (result) { onUpdated(result); toast.success('پیش‌نویس سند آماده شد.'); }
  }

  async function post() {
    if (!item.version || !item.digest || reviewDirty) return;
    const result = await submit(() => settlementsApi.post(id,item.direction,item.id,item.version!,item.digest!));
    if (result) { onUpdated(result); toast.success('ثبت قطعی انجام شد.'); }
  }

  async function prepareReversal() {
    const iso = journalDateToIso(date);
    if (!iso || !reason.trim()) return reject({ reason: 'تاریخ و دلیل برگشت را وارد کنید.' });
    const body = { document_date: iso, reason: reason.trim() };
    const journal = await submit(() => settlementsApi.prepareReversal(id,item.direction,item.id,body,requestKey(body)));
    if (journal) setReversal(journal);
  }

  async function postReversal() {
    if (!reversal) return;
    const result = await submit(() => settlementsApi.postReversal(id,item.direction,item.id,reversal));
    if (result) { toast.success('برگشت ثبت شد.'); onUpdated({ ...item, status: 'reversed', reversal_id: result.id }); setReverse(false); }
  }

  return <Dialog open title={item.counterparty_name} placement="end" onClose={() => { if (!busy) onClose(); }}>
    <div className="flex flex-col gap-4">
      <Badge tone={item.status === 'posted' ? 'success' : 'neutral'}>{statusLabels[item.status]}</Badge>
      <p>{formatDate(item.settlement_date)} · {money(item.amount_irr)} · {item.instrument_name}</p>
      {item.bank_fee_irr != null && <p>کارمزد بانکی {money(item.bank_fee_irr)}</p>}
      <p className="text-sm">{item.reference}{item.number && <> · <bdi dir="ltr">{item.number}</bdi></>}</p>{item.currency_code&&item.original_amount?<p>{formatOrderQuantity(item.original_amount)} {item.currency_code} · نرخ {item.settlement_rate_irr}</p>:null}
      {item.journal_id ? <ButtonLink href={`/companies/${id}/journals/${item.journal_id}`}>مشاهدهٔ سند حسابداری</ButtonLink> : null}
      {canPrepare ? <>
        <TextField id="settlement-review-evidence" label="مدرک یا توضیح تخصیص" required value={evidence} onChange={(e) => setEvidence(e.target.value)} error={fieldErrors.evidence} />
        {openItems.loading ? <SkeletonRows /> : openItems.error ? <ErrorState message={errorMessage(openItems.error)} /> : openItems.data?.filter((row)=>(row.currency_code??'IRR')===(item.currency_code??'IRR')).map((row, i) => <div key={row.invoice_id} className="rounded-panel bg-canvas p-3">
          <p>فاکتور {row.invoice_reference} · مانده {money(row.open_irr)}</p>
          {item.currency_code?<TextField id={`settlement-original-${i}`} label={`تخصیص ارزی (${item.currency_code})`} value={originalAllocations[row.invoice_id]??''} onChange={(e)=>setOriginalAllocations((current)=>({...current,[row.invoice_id]:e.target.value}))}/>:null}
          <AmountField id={`settlement-allocation-${i}`} label={item.currency_code?"مبلغ دفتری تخصیص (ریال)":"مبلغ تخصیص (ریال)"} value={allocations[row.invoice_id] ?? ''} onValueChange={(amount) => setAllocations((current) => ({ ...current, [row.invoice_id]: amount }))} />
        </div>)}
        <Button busy={busy} busyLabel="در حال آماده‌سازی" variant="secondary" onClick={() => void prepare()}>آماده‌سازی پیش‌نویس سند</Button>
      </> : null}
      {item.entries.length ? <>
        <p>نسخهٔ {toPersianDigits(String(item.version))} · تخصیص {money(item.allocated_irr)} · پیش‌دریافت یا پیش‌پرداخت {money(item.advance_irr)}</p>
        <Table caption="ردیف‌های سند"><THead><tr><TH>حساب</TH><TH>طرف</TH><TH>مبلغ</TH></tr></THead><tbody>{item.entries.map((entry,i) => <TR key={i}><TD>{entry.account_title}</TD><TD>{entry.side === 'debit' ? 'بدهکار' : 'بستانکار'}</TD><TD>{money(entry.amount_irr)}</TD></TR>)}</tbody></Table>
        {canPost && item.status === 'draft' ? <Button busy={busy} disabled={reviewDirty} busyLabel="در حال ثبت" onClick={() => void post()}>تأیید نسخه و ثبت قطعی</Button> : null}
      </> : null}
      {item.status==='posted'&&Number(item.advance_irr??0)>0?(item.purchase_order_id||item.sales_order_id?<AdvanceApplicationsPanel settlement={item} onUpdated={onUpdated}/>:<p className="text-sm text-muted">پیش‌پرداخت یا پیش‌دریافت بدون سفارش مرتبط ثبت شده است. برای تخصیص به فاکتور، گردش اصلاح و ثبت با سفارش مرتبط را بررسی کنید.</p>):null}
      {item.status === 'posted' && can('settlements','create') && !reverse ? <Button variant="secondary" onClick={() => setReverse(true)}>برگشت دریافت یا پرداخت</Button> : null}
      {reverse && !reversal ? <>
        <TextField calendar id="settlement-review-date" label="تاریخ برگشت" value={date} onChange={(e) => setDate(e.target.value)} />
        <TextField id="settlement-review-reason" label="دلیل برگشت" value={reason} onChange={(e) => setReason(e.target.value)} error={fieldErrors.reason} />
        <Button busy={busy} onClick={() => void prepareReversal()}>آماده‌سازی برگشت</Button>
      </> : reverse && reversal ? <>
        <p>نسخهٔ {toPersianDigits(String(reversal.version))} · جمع بدهکار {money(reversal.total_debit_irr)} · جمع بستانکار {money(reversal.total_credit_irr)}</p>
        <Table caption="ردیف‌های برگشت"><THead><tr><TH>حساب</TH><TH>طرف</TH><TH>مبلغ</TH></tr></THead><tbody>{reversal.lines.map((line,i) => <TR key={i}><TD>{line.account_title}</TD><TD>{line.side === 'debit' ? 'بدهکار' : 'بستانکار'}</TD><TD>{money(line.amount_irr)}</TD></TR>)}</tbody></Table>
        {canPost ? <Button busy={busy} onClick={() => void postReversal()}>تأیید و ثبت برگشت</Button> : null}
      </> : null}
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
