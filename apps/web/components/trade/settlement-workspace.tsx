'use client';
import { RestartIcon as ArrowCounterClockwiseIcon } from '@solar-icons/react/linear/restart';
import { ArrowLeftDownIcon as ArrowDownLeftIcon } from '@solar-icons/react/linear/arrow-left-down';
import { ArrowRightUpIcon as ArrowUpRightIcon } from '@solar-icons/react/linear/arrow-right-up';
import { TransferHorizontalIcon as ArrowsLeftRightIcon } from '@solar-icons/react/linear/transfer-horizontal';
import { DocumentsIcon as FilesIcon } from '@solar-icons/react/line-duotone/documents';
import { HourglassIcon } from '@solar-icons/react/line-duotone/hourglass';
import { AdvanceApplicationsPanel } from './advance-applications-panel';
import { CreateSettlement } from './settlement-entry';
import type { Metric } from '@/components/ui/list-statistics';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useEffect, useRef, useState } from 'react';
import { TransferBadge, transferLabels } from '@/components/treasury/transfer-status';
import { TransferEntry } from '@/components/treasury/transfer-entry';
import type { TreasuryTransfer } from '@/lib/api/treasury';
import { creditInstrumentsApi } from '@/lib/api/credit-instruments';
import { AmountField } from '@/components/ui/amount-field';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { ConfirmDialog, DialogPresence } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { useSettlementRegister } from '@/hooks/use-settlement-registers';
import { errorMessage } from '@/lib/api/messages';
import { settlementsApi, type Direction, type Settlement } from '@/lib/api/settlements';
import { useAllocationCommands } from '@/hooks/use-settlement-commands';
import { useSettlementAllocations } from '@/hooks/use-settlement-allocations';
import { DocumentEntryLines, DocumentEntryRow } from '@/components/ui/document-entry';
import { bankDetails, TreasuryRecord } from '@/components/treasury/treasury-summary';
import { useTreasuryBranchName } from '@/components/treasury/credit-controls';
import { DetailActions, detailIcon } from '@/components/ui/detail';
import type { Journal } from '@/lib/api/journals';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, tradeOrderPath } from '@/lib/trade-orders';

const statusLabels = { unprepared: 'ثبت اولیه', draft: 'پیش‌نویس سند', posted: 'ثبت قطعی', reversed: 'برگشت‌خورده' };
const money = (value: string | null | undefined) => value == null ? '—' : formatOrderAmount(value);

export function SettlementWorkspace({ direction: scope, initialCheckId, initialSettlementId, transfersOnly = false }: { transfersOnly?: boolean; direction?: Direction; initialCheckId?: string; initialSettlementId?: string }) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [creating, setCreating] = useState(Boolean(initialCheckId));
  const createButton = useRef<HTMLButtonElement>(null);
  const wasCreating = useRef(false);
  useEffect(() => {
    if (wasCreating.current && !creating) createButton.current?.focus();
    wasCreating.current = creating;
  }, [creating]);
  const [checkContext, setCheckContext] = useState(initialCheckId);
  const { directions, showTransfers, list } = useSettlementRegister(scope, transfersOnly, !initialSettlementId);
  const direction = directions[0];
  const initialCheck = useResource(checkContext && creating && can('treasury','view') && can('treasury','create') && can('checks','view') && can('settlements','create') ? `settlement-check:${id}:${checkContext}` : null,
    (signal) => creditInstrumentsApi.check(id, checkContext!, signal));
  const detail = useResource(initialSettlementId && direction ? `settlement:${id}:${direction}:${initialSettlementId}` : null,
    signal => settlementsApi.get(id, direction, initialSettlementId!, signal));
  const canTransfer = showTransfers && can('treasury_transfers', 'create');
  const canSettle = Boolean(direction) && can('settlements', 'create');
  if (!direction && !showTransfers) return <EmptyState title="به این فهرست دسترسی ندارید." />;
  const amounts: Metric[] = [];
  if (directions.includes('receipt')) {
    amounts.push({ label: 'دریافت قطعی', kind: 'sum', group: 'receipt', icon: ArrowDownLeftIcon });
  }
  if (directions.includes('payment')) {
    amounts.push({ label: 'پرداخت قطعی', kind: 'sum', group: 'payment', icon: ArrowUpRightIcon });
  }
  if (showTransfers) {
    amounts.push({ label: 'انتقال قطعی', kind: 'sum', group: 'received', icon: ArrowsLeftRightIcon });
  }
  const combined = directions.length === 2 || (directions.length === 1 && showTransfers);
  const title = !direction ? 'انتقال وجه' : combined ? 'اسناد دریافت و پرداخت' : direction === 'receipt' ? 'اسناد دریافت' : 'اسناد پرداخت';
  const createLabel = !direction ? 'ثبت انتقال وجه' : combined ? 'ثبت سند' : direction === 'receipt' ? 'ثبت دریافت' : 'ثبت پرداخت';
  const detailPath = (item: Settlement) => `/companies/${id}/treasury/${item.direction === 'receipt' ? 'receipts' : 'payments'}?settlement=${item.id}`;
  const openTransfer = (record: TreasuryTransfer) => {
    setCreating(false);
    router.push(`/companies/${id}/treasury/transfers/${record.id}`);
  };
  const check = initialCheck.data;
  const validCheck = check?.direction === direction && check?.status === 'registered';

  if (initialSettlementId && direction) {
    if (detail.loading) return <Panel><SkeletonRows /></Panel>;
    if (detail.error) return <ErrorState message={errorMessage(detail.error)} action={<Button onClick={detail.reload}>تلاش مجدد</Button>} />;
    if (detail.data) return <SettlementDetails key={detail.data.id} item={detail.data} onUpdated={detail.setData} />;
  }
  if (creating && canTransfer && !canSettle) {
    return <TransferEntry onClose={() => setCreating(false)} onCreated={openTransfer} />;
  }
  if (canSettle && creating && !initialCheck.loading && !initialCheck.error && (!checkContext || validCheck)) {
    return <CreateSettlement key={directions.join()} direction={direction} choices={directions} initialCheck={check}
      onTransfer={canTransfer ? openTransfer : undefined}
      onClose={() => setCreating(false)} onCreated={item => { setCreating(false); router.push(detailPath(item)); }} />;
  }

  return <>
    <PageHeader inlineActions icon={<ReceiptIcon size={24} />} title={title} actions={
      (canTransfer || canSettle) && <Button ref={createButton} onClick={() => { setCheckContext(undefined); setCreating(true); }}>{createLabel}</Button>
    } />
    <TableToolbarScope><Panel className="grid gap-3">
      {canSettle && <TableExchange>
        <WorkbookImportButton kind="settlement-drafts" title="ورود پیش‌نویس دریافت و پرداخت" label="ورود پیش‌نویس از اکسل" onConfirmed={list.reload} />
      </TableExchange>}
      {list.loading ? <SkeletonRows /> : list.error ? <ErrorState message={errorMessage(list.error)}
        action={<Button onClick={list.reload}>تلاش مجدد</Button>} /> : <Table assistantRows stickyFirstColumn caption={title}
        statistics={{ metrics: [
          { label: 'تعداد اسناد', kind: 'count', icon: FilesIcon },
          amounts[0],
          amounts[1] ?? { label: 'برگشت‌خورده', kind: 'count', group: 'reversed', icon: ArrowCounterClockwiseIcon },
          amounts[2] ?? { label: 'در جریان', kind: 'count', group: 'pending', icon: HourglassIcon },
        ] }}
        emptyContent={<EmptyState icon={<ReceiptIcon size={40} />}
          title={!direction ? 'انتقال وجهی ثبت نشده است' : combined ? 'سندی ثبت نشده است' : direction === 'receipt' ? 'دریافتی ثبت نشده است' : 'پرداختی ثبت نشده است'} />}>
        <THead><tr>
          <TH>{combined && showTransfers ? 'طرف حساب / مرجع' : direction ? 'طرف حساب' : 'مرجع'}</TH>
          <TH type="options">نوع سند</TH><TH>تاریخ</TH><TH>مبلغ</TH><TH>کارمزد بانکی</TH>
          <TH>روش</TH><TH>وضعیت</TH><TH>سند</TH>
        </tr></THead>
        <tbody>{list.data?.map(document => {
          if (document.type === 'transfer') {
            const item = document.record;
            const href = `/companies/${id}/treasury/transfers/${item.id}`;
            return <TR key={`transfer:${item.id}`}
              statistics={{ groups: [item.status === 'received' || item.status === 'reversed' ? item.status : 'pending'],
                amountIrr: item.amount_irr }} detail={href}>
              <TD><TableDataLink href={href}>{item.reference}</TableDataLink></TD>
              <TD>انتقال</TD>
              <TD>{formatDate(document.date)}</TD>
              <TD>{money(item.amount_irr)}</TD>
              <TD>{money(item.bank_fee_irr)}</TD>
              <TD>
                انتقال وجه
                <p className="text-xs text-muted">{item.source_name || '—'} ← {item.destination_name || '—'}</p>
              </TD>
              <TD value={transferLabels[item.status]}><TransferBadge status={item.status} /></TD>
              <TD>
                <bdi dir="ltr">{item.number ?? '—'}</bdi>
                {item.dispatch?.journal_number && <p>خروج <bdi dir="ltr">{item.dispatch.journal_number}</bdi></p>}
                {item.receipt?.journal_number && <p>دریافت <bdi dir="ltr">{item.receipt.journal_number}</bdi></p>}
              </TD>
            </TR>;
          }
          const item = document.record;
          return <TR key={`${item.direction}:${item.id}`}
            statistics={{ groups: [item.status === 'posted' ? item.direction : item.status === 'reversed' ? 'reversed' : 'pending'],
              amountIrr: item.amount_irr }} detail={detailPath(item)}>
            <TD><TableDataLink href={detailPath(item)}>{item.counterparty_name}</TableDataLink></TD>
            <TD>{item.direction === 'receipt' ? 'دریافت' : 'پرداخت'}</TD>
            <TD>{formatDate(document.date)}</TD>
            <TD>{money(item.amount_irr)}</TD>
            <TD>{money(item.bank_fee_irr)}</TD>
            <TD>{item.instrument_name}</TD>
            <TD value={statusLabels[item.status]}><Badge tone={item.status === 'posted' ? 'success' : 'neutral'}>{statusLabels[item.status]}</Badge></TD>
            <TD><bdi dir="ltr">{item.number ?? item.journal_number ?? '—'}</bdi></TD>
          </TR>;
        })}</tbody>
      </Table>}
    </Panel></TableToolbarScope>
    {creating && initialCheck.loading ? <Panel><SkeletonRows rows={2}/></Panel> : null}
    {creating && initialCheck.error ? <ErrorState message={errorMessage(initialCheck.error)} action={<Button onClick={() => setCreating(false)}>بستن</Button>}/> : null}
    {creating && checkContext && !initialCheck.loading && !initialCheck.error && !validCheck ?
      <ErrorState message="چک برای این دریافت یا پرداخت در دسترس نیست." action={<Button onClick={() => {setCheckContext(undefined);setCreating(false);}}>بستن</Button>}/> : null}
  </>;
}

export function SettlementDetails({ item, onClose, onUpdated, inline }: { inline?: boolean; item: Settlement; onClose?: () => void; onUpdated: (item: Settlement) => void }) {
  const { company: { company_id: id }, can } = useCompany();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const [evidence, setEvidence] = useState(item.evidence ?? '');
  const [reverse, setReverse] = useState(false);
  const [reason, setReason] = useState('');
  const [date, setDate] = useState(() => journalDateInput(item.settlement_date));
  const [reversal, setReversal] = useState<Journal | null>(null);
  const requestKey = useTradeDraftRequestKey();
  const treasuryInstrument = item.instrument_kind === 'check' || item.instrument_kind === 'payment_channel';
  const reversibleInstrument = item.instrument_kind === 'cash_box' || item.instrument_kind === 'check' ||
    (item.instrument_kind === 'bank_account' && Boolean(item.currency_code));
  const appliedAdvance = item.remaining_advance_irr != null && item.advance_irr != null &&
    BigInt(item.remaining_advance_irr) < BigInt(item.advance_irr);
  const canReverse = item.status === 'posted' && reversibleInstrument && !appliedAdvance &&
    can('settlements','create') && can('journals','create') && (item.instrument_kind !== 'check' || can('treasury','create'));
  const canPrepare = (!treasuryInstrument || can('treasury', 'create')) && can('settlements','create') && can('journals','create') && (item.status === 'unprepared' || item.status === 'draft');
  const canPost = (!treasuryInstrument || can('treasury', 'approve')) && can('settlements','approve') && can('journals','approve') && can('journals','post');
  const review = useSettlementAllocations(item, canPrepare);
  const branchName = useTreasuryBranchName(item.branch_id);
  const orderId = item.sales_order_id ?? item.purchase_order_id;
  const orderPath = tradeOrderPath(id, item.direction === 'receipt' ? 'sale' : 'purchase');
  const { openItems } = review;
  const fieldMap: Record<string, string> = { settlement_date: 'allocations' };
  review.allocations.forEach((row, index) => {
    for (const field of ['invoice_id', 'amount_irr', 'original_amount']) {
      fieldMap[`allocations.${index}.${field}`] = `allocations.${row.invoice_id}`;
    }
  });
  const prefix = inline ? 'assistant-review-' + item.direction : 'settlement-review';
  const { busy, fieldErrors, formError, submit, reject, clearFieldErrors, clearErrors } = useFormSubmit(prefix, fieldMap);
  useAllocationCommands(item, review, !!inline && canPrepare, busy);
  const reviewDirty = canPrepare && (evidence.trim() !== (item.evidence ?? '') || review.dirty);
  const reviewBlocked = canPrepare && (openItems.loading || Boolean(openItems.error) || Object.keys(review.errors).length > 0);
  const advanceLabel = item.direction === 'receipt' ? 'پیش‌دریافت' : 'پیش‌پرداخت';
  const unit = item.currency_code || 'ریال';
  const remaining = review.formattedRemaining;

  async function prepare() {
    const errors = {
      ...(!evidence.trim() ? { evidence: 'مدرک یا توضیح تخصیص را وارد کنید.' } : {}),
      ...review.errors,
    };
    if (Object.keys(errors).length) return reject(errors);
    const result = await submit(() => settlementsApi.prepare(id, item.direction, item.id, {
      version: item.version, evidence: evidence.trim(), allocations: review.allocations,
    }));
    if (result) {
      setEvidence(result.evidence ?? '');
      onUpdated(result);
      toast.success('پیش‌نویس سند آماده شد.');
    }
  }

  async function post() {
    if (!item.version || !item.digest || reviewDirty || reviewBlocked || !confirm || !canPost) return;
    const result = await submit(() => settlementsApi.post(id,item.direction,item.id,item.version!,item.digest!));
    if (result) { setConfirm(false); onUpdated(result); toast.success('ثبت قطعی انجام شد.'); }
  }

  async function prepareReversal() {
    const iso = journalDateToIso(date);
    if (!iso || iso < item.settlement_date || !reason.trim()) return reject({
      ...(!iso || iso < item.settlement_date ? { document_date: 'تاریخ برگشت باید در تاریخ سند یا پس از آن باشد.' } : {}),
      ...(!reason.trim() ? { reason: 'دلیل برگشت را وارد کنید.' } : {}),
    });
    const body = { document_date: iso, reason: reason.trim() };
    const journal = await submit(() => settlementsApi.prepareReversal(id,item.direction,item.id,body,requestKey(body)));
    if (journal) setReversal(journal);
  }

  async function postReversal() {
    if (!reversal) return;
    const result = await submit(() => settlementsApi.postReversal(id,item.direction,item.id,reversal));
    if (result) {
      toast.success('برگشت ثبت شد.');
      onUpdated({ ...item, status: 'reversed', reversal_id: result.id });
      setReverse(false);
      setReversal(null);
    }
  }

  const actions = canPrepare ? (
      <Button busy={busy} disabled={openItems.loading || Boolean(openItems.error) || (item.status === 'draft' && !reviewDirty)}
        busyLabel="در حال آماده‌سازی" variant="secondary" onClick={() => void prepare()}>
        {item.status === 'draft' ? 'به‌روزرسانی پیش‌نویس' : 'آماده‌سازی پیش‌نویس سند'}
      </Button>
    ) : reverse && !reversal ? (
      <Button busy={busy} onClick={() => void prepareReversal()}>آماده‌سازی برگشت</Button>
    ) : undefined;
  const content = (
    <div className="flex flex-col gap-4">
      <TreasuryRecord embedded={inline} label={item.direction === 'receipt' ? 'مبلغ دریافت' : 'مبلغ پرداخت'}
        amount={item.amount_irr} details={[
          ...bankDetails(item.amount_irr, item.bank_fee_irr, item.direction),
          ...(item.currency_code && item.original_amount ? [
            ['مبلغ ارزی', `${formatOrderQuantity(item.original_amount)} ${item.currency_code}`],
            ['نرخ ارز', money(item.settlement_rate_irr)],
            ['تاریخ نرخ', item.settlement_rate_effective_date ? formatDate(item.settlement_rate_effective_date) : 'نامشخص'],
            ['منبع نرخ', item.settlement_rate_source ?? 'نامشخص'],
            ['نسخهٔ نرخ', item.settlement_rate_version ? toPersianDigits(String(item.settlement_rate_version)) : 'نامشخص'],
          ] as const : []),
          ...(item.allocated_irr != null ? [['تخصیص ثبت‌شده', money(item.allocated_irr)] as const] : []),
          ...(item.advance_irr != null ? [[advanceLabel, money(item.advance_irr)] as const] : []),
        ]} fields={[
          ['تاریخ سند', formatDate(item.settlement_date), 'date'],
          ['طرف حساب', item.counterparty_name, 'person'],
          ['وضعیت', <Badge key="status" tone={item.status === 'posted' ? 'success' : 'neutral'}>{statusLabels[item.status]}</Badge>, 'status'],
          ['روش تسویه', item.instrument_name, 'channel'],
          ['مرجع', item.reference, 'reference'],
          ['شعبه', branchName, 'branch'],
          ...(item.number ? [['شماره سند', item.number, 'reference'] as const] : []),
          ...(item.version ? [['نسخهٔ سند', toPersianDigits(String(item.version)), 'version'] as const] : []),
          ...(!canPrepare && item.evidence ? [['مدرک تخصیص', item.evidence, 'evidence'] as const] : []),
        ]}>
        <DetailActions>
          {item.journal_id && can('journals','view') && <ButtonLink variant="soft" icon={detailIcon('evidence')}
            href={`/companies/${id}/journals/${item.journal_id}`}>سند حسابداری</ButtonLink>}
          {item.reversal_id && can('journals','view') && <ButtonLink variant="soft" icon={detailIcon('link')}
            href={`/companies/${id}/journals/${item.reversal_id}`}>سند برگشت</ButtonLink>}
          {orderId && can(item.direction === 'receipt' ? 'sales' : 'purchasing', 'view') && <ButtonLink variant="soft" icon={detailIcon('link')} href={`${orderPath}/${orderId}`}>سفارش مرتبط</ButtonLink>}
          {item.instrument_kind === 'check' && can('checks','view') && <ButtonLink variant="soft" icon={detailIcon('link')}
            href={`/companies/${id}/treasury/checks/${item.instrument_id}`}>چک مرتبط</ButtonLink>}
        </DetailActions>
      </TreasuryRecord>
      {canPrepare ? <>
        <Panel><TextField id={prefix + '-evidence'} label="مدرک یا توضیح تخصیص" required maxLength={240}
          disabled={busy} value={evidence} onChange={event => {
            setEvidence(event.target.value);
            clearFieldErrors(['evidence']);
          }} error={fieldErrors.evidence} /></Panel>
        {openItems.loading ? <SkeletonRows /> : openItems.error ? <ErrorState message={errorMessage(openItems.error)}
          action={<Button onClick={openItems.reload}>تلاش مجدد</Button>} /> :
          <DocumentEntryLines id={prefix + '-allocations'} title="تخصیص به فاکتورها"
            error={fieldErrors.allocations} before={!review.rows.length && <p className="text-sm text-muted">فاکتور باز قابل تخصیص وجود ندارد.</p>}
            totals={remaining !== null && <p className="rounded-control bg-analytical-soft p-3 text-sm" role="status">
              {review.errors.allocations ? 'مبلغ تخصیص‌نیافته' : advanceLabel} <bdi>{remaining} {unit}</bdi>
            </p>}>
            {review.rows.map((row, index) => {
              const field = `allocations.${row.invoice_id}`;
              const value = review.values[row.invoice_id] ?? '';
              const allocation = review.allocations.find(entry => entry.invoice_id === row.invoice_id);
              return <DocumentEntryRow key={row.invoice_id} label={`فاکتور ${row.invoice_reference}`} className="max-sm:grid-cols-1">
                <div className="min-w-0">
                  <p className="wrap-anywhere">{inline && <span className="text-muted">ردیف {toPersianDigits(String(index + 1))} · </span>}{row.invoice_reference}</p>
                  <p className="text-sm text-muted">ماندهٔ باز {item.currency_code
                    ? row.open_original_amount ? `${formatOrderQuantity(row.open_original_amount)} ${unit}` : '—'
                    : money(row.open_irr)}</p>
                </div>
                <AmountField id={prefix + '-' + field} label={`مبلغ تخصیص (${unit})`}
                  value={value} disabled={busy} error={fieldErrors[field]}
                  hint={item.currency_code && allocation ? `مبلغ دفتری ${money(allocation.amount_irr)}` : undefined}
                  onValueChange={amount => {
                    review.change(row.invoice_id, amount);
                    clearFieldErrors([field, 'allocations']);
                  }} />
              </DocumentEntryRow>;
            })}
          </DocumentEntryLines>}
      </> : null}
      {canPrepare && item.status === 'draft' && !reviewDirty && !openItems.loading && !openItems.error && review.errors.allocations &&
        <FormMessage>{review.errors.allocations}</FormMessage>}
      {item.entries.length ? <>
        {!canPrepare && item.allocations.length > 0 && <Table caption="تخصیص به فاکتورها">
          <THead><tr><TH>فاکتور</TH><TH>مبلغ تخصیص</TH>{item.currency_code && <TH>مبلغ ارزی</TH>}</tr></THead>
          <tbody>{item.allocations.map(row => <TR key={row.invoice_id}>
            <TD>{row.invoice_reference}</TD><TD>{money(row.amount_irr)}</TD>
            {item.currency_code && <TD>{row.original_amount ? formatOrderQuantity(row.original_amount) : '—'} {item.currency_code}</TD>}
          </TR>)}</tbody>
        </Table>}
        {item.status === 'draft' && reviewDirty && <p className="text-sm text-muted" role="status">
          برای تأیید تغییرات، ابتدا پیش‌نویس سند را به‌روزرسانی کنید.
        </p>}
        <Table caption="ردیف‌های سند"><THead><tr><TH>حساب</TH><TH>طرف</TH><TH>مبلغ</TH></tr></THead><tbody>{item.entries.map((entry,i) => <TR key={i}><TD>{entry.account_title}</TD><TD>{entry.side === 'debit' ? 'بدهکار' : 'بستانکار'}</TD><TD>{money(entry.amount_irr)}</TD></TR>)}</tbody></Table>
        {canPost && item.status === 'draft' && <Button busy={busy} disabled={reviewDirty || reviewBlocked} className="self-start" onClick={() => setConfirm(true)}>
          تأیید نسخه و ثبت قطعی
        </Button>}
      </> : null}
      {item.status==='posted'&&BigInt(item.advance_irr??0)>0n?(item.purchase_order_id||item.sales_order_id?can('advance_applications','view') && can('journals','view') && <AdvanceApplicationsPanel settlement={item} onUpdated={onUpdated}/>:<p className="text-sm text-muted">پیش‌پرداخت یا پیش‌دریافت بدون سفارش مرتبط ثبت شده است. برای تخصیص به فاکتور، گردش اصلاح و ثبت با سفارش مرتبط را بررسی کنید.</p>):null}
      {canReverse && !reverse ? <Button variant="secondary" onClick={() => setReverse(true)}>برگشت دریافت یا پرداخت</Button> : null}
      {item.status === 'posted' && !reversibleInstrument && <p className="text-sm text-muted">
        برگشت مستقیم برای این روش تسویه در دسترس نیست.
      </p>}
      {item.status === 'posted' && appliedAdvance && <p className="text-sm text-muted">
        این سند دارای پیش‌پرداخت یا پیش‌دریافت اعمال‌شده است و امکان برگشت ندارد.
      </p>}
      {reverse && !reversal ? <Panel className="grid gap-3 sm:grid-cols-2">
        <TextField calendar id={prefix + '-document_date'} label="تاریخ برگشت" required value={date}
          error={fieldErrors.document_date} onChange={(e) => setDate(e.target.value)} />
        <TextField id={prefix + '-reason'} label="دلیل برگشت" required maxLength={240} value={reason}
          onChange={(e) => setReason(e.target.value)} error={fieldErrors.reason} />
      </Panel> : reverse && reversal ? <>
        <p>نسخهٔ {toPersianDigits(String(reversal.version))} · جمع بدهکار {money(reversal.total_debit_irr)} · جمع بستانکار {money(reversal.total_credit_irr)}</p>
        <Table caption="ردیف‌های برگشت"><THead><tr><TH>حساب</TH><TH>طرف</TH><TH>مبلغ</TH></tr></THead><tbody>{reversal.lines.map((line,i) => <TR key={i}><TD>{line.account_title}</TD><TD>{line.side === 'debit' ? 'بدهکار' : 'بستانکار'}</TD><TD>{money(line.amount_irr)}</TD></TR>)}</tbody></Table>
        {canPost ? <Button busy={busy} onClick={() => void postReversal()}>تأیید و ثبت برگشت</Button> : null}
      </> : null}
      {!confirm && <FormMessage>{formError}</FormMessage>}
      <DialogPresence>{confirm && <ConfirmDialog open busy={busy} title="تأیید ثبت قطعی" confirmLabel="ثبت قطعی"
        description={<><p>{item.reference} · نسخهٔ {toPersianDigits(String(item.version))}</p>
          <p>{item.counterparty_name} · {formatDate(item.settlement_date)} · {money(item.amount_irr)}</p></>}
        error={formError} onCancel={() => { if (!busy) { setConfirm(false); clearErrors(); } }} onConfirm={post} />}</DialogPresence>
    </div>
  );
  return <>
    <PageHeader icon={<ReceiptIcon size={24} />} title={item.direction === 'receipt' ? 'سند دریافت' : 'سند پرداخت'}
      actions={<>{actions}{inline && onClose && <Button variant="secondary" disabled={busy} onClick={onClose}>بستن</Button>}</>} />
    {content}
  </>;
}
