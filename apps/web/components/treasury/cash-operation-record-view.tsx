'use client';
import { detailIcon, type DetailValue } from '@/components/ui/detail';

import { CashOutIcon as CashRegisterIcon } from '@solar-icons/react/line-duotone/cash-out';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { chartApi } from '@/lib/api/chart';
import { paymentChannelsApi } from '@/lib/api/payment-channels';
import { creditInstrumentsApi, type TreasuryCheck, type Commitment } from '@/lib/api/credit-instruments';
import { masterApi } from '@/lib/api/master-data';
import { paymentChannelHref } from '@/lib/settings-catalog';
import { errorMessage } from '@/lib/api/messages';
import { treasuryDocumentsApi, type TreasuryDocument } from '@/lib/api/treasury-documents';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { adjustmentAccounts, documentStatusLabels, operationLabels, treasuryDocumentLabels } from './cash-operation-types';
import { useTreasuryBranchName } from './credit-controls';
import { DocumentEntries } from './document-entries';
import { TreasuryRecord } from './treasury-summary';
import { CashOperationReversals } from './cash-operation-reversals';

export function CashOperationRecordView({ documentId }: { documentId: string }) {
  const { company: { company_id: id }, can } = useCompany();
  const resource = useResource(`cash-document:${id}:${documentId}`, (signal) => treasuryDocumentsApi.get(id, documentId, signal));
  const document = resource.data;
  const isCashOperation = document && (Object.hasOwn(operationLabels, document.kind));
  const isCheck = document?.kind.startsWith('check_');
  const isChannel = document?.kind.startsWith('channel_');
  const relatedHref = document && (isChannel
    ? paymentChannelHref(id, document.scope_id)
    : `/companies/${id}/treasury/${isCheck ? 'checks' : 'commitments'}/${document.scope_id}`);
  return <>
    <PageHeader title={document ? treasuryDocumentLabels[document.kind] ?? 'عملیات بانکداری' : 'جزئیات عملیات'} icon={<CashRegisterIcon size={24} />} />
    {resource.loading && !document ? <Panel><SkeletonRows /></Panel> : resource.error ? <Panel><ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>} /></Panel> :
      document && (Object.hasOwn(treasuryDocumentLabels, document.kind) ? <>
        {isCashOperation ? <DocumentSummary record={document} /> : isChannel ? <ChannelEventSummary record={document} /> : <EventSummary record={document} />}
        {document.payload.transfer_id && can('treasury_transfers', 'view') && <ButtonLink className="self-start" variant="soft" icon={detailIcon('link')}
          href={`/companies/${id}/treasury/transfers/${document.payload.transfer_id}`}>انتقال مرتبط</ButtonLink>}
        {relatedHref && !isCashOperation && (!isChannel || can('payment_channels', 'view')) && (!isCheck || can('checks', 'view')) && (isChannel || isCheck || can('treasury_commitments', 'view')) ? <ButtonLink className="self-start" variant="soft" icon={detailIcon('link')} href={relatedHref}>{isCheck ? 'چک مرتبط' : isChannel ? 'کانال مرتبط' : 'تعهد مرتبط'}</ButtonLink> : null}
        {can('journals','view') && document.status !== 'balanced' && <PostingPanel key={`${document.id}:${document.journal_version}`} record={document} onUpdated={resource.setData} />}
        {can('journals','view') && (document.status === 'posted' || document.status === 'reversed') &&
          <CashOperationReversals record={document} onUpdated={resource.reload} />}
      </> : <Panel><ErrorState message="این نوع عملیات در این بخش قابل بررسی نیست." /></Panel>)}
  </>;
}

function ChannelEventSummary({ record }: { record: TreasuryDocument }) {
  const { company: { company_id: id }, can } = useCompany();
  const channels = useResource(can('payment_channels', 'view') ? `payment-channels:${id}` : null, (signal) => paymentChannelsApi.list(id, signal));
  const banks = useResource(can('bank_accounts','view') ? `treasury-banks:${id}` : null,
    (signal) => masterApi.list(id,'bank_account', signal));
  const receipts = useResource(record.payload.allocations && can('payment_channels','view') && can('journals','view') ? `channel-receipts:${id}:${record.scope_id}` : null,
    (signal) => paymentChannelsApi.receipts(id, record.scope_id, signal));
  const allocations = Object.entries(record.payload.allocations ?? {});
  return <TreasuryRecord label={record.kind === 'channel_payout' ? 'واریز خالص' : 'مبلغ'} amount={record.payload.amount_irr}
    details={[
      ...(record.payload.fee_irr != null ? [['کارمزد', formatOrderAmount(record.payload.fee_irr)] as const] : []),
      ...(allocations.length ? [['جمع تخصیص رسید', formatOrderAmount(allocations.reduce((sum, [, amount]) => sum + BigInt(amount), 0n).toString())] as const] : []),
    ]} fields={[
      ...useOperationFields(record),
      ['کانال دریافت', channels.data?.find(row => row.id === record.scope_id)?.name ?? '—', 'channel'],
      ...(record.payload.instrument_id ? [['حساب بانکی', banks.data?.find(row => row.id === record.payload.instrument_id)?.name ?? '—', 'account'] as const] : []),
    ]}>
    {allocations.length>0&&<section className="grid gap-2"><h3 className="font-medium">رسید‌های تخصیص‌یافته</h3>{allocations.map(([receiptId,amount])=>{
      const receipt=receipts.data?.find(row=>row.id===receiptId);
      return <div key={receiptId} className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-border bg-surface p-3 text-sm">
        {receipt&&can('journals','view')?<ButtonLink variant="ghost" href={`/companies/${id}/journals/${receipt.journal_id}`}>{receipt.reference}</ButtonLink>:<span dir="ltr">{receipt?.reference??receiptId}</span>}
        <span>{formatOrderAmount(amount)}</span>
      </div>;
    })}</section>}
  </TreasuryRecord>;
}

function useOperationFields(record: TreasuryDocument): DetailValue[] {
  const branchName = useTreasuryBranchName(record.branch_id);
  return [
    ['تاریخ سند', formatDate(record.document_date), 'date'],
    ['شعبه', branchName, 'branch'],
    ['مرجع', record.payload.transfer_id ? record.evidence : record.reference, 'reference'],
    ['وضعیت', <Badge key="status" tone={record.status === 'posted' || record.status === 'balanced' ? 'success' : record.status === 'draft' ? 'warning' : 'neutral'}>{documentStatusLabels[record.status]}</Badge>, 'status'],
    ...(record.number ? [['شماره سند', record.number, 'reference'] as const] : []),
    ['مدرک عملیات', record.evidence, 'evidence'],
  ];
}

function EventSummary({ record }: { record: TreasuryDocument }) {
  const { company: { company_id: id }, can } = useCompany();
  const checkEvent = record.kind.startsWith('check_');
  const source = useResource<TreasuryCheck | Commitment>(can(checkEvent ? 'checks' : 'treasury_commitments', 'view') ? `credit-source:${id}:${record.scope_id}` : null, (signal) => checkEvent
    ? creditInstrumentsApi.check(id, record.scope_id, signal) : creditInstrumentsApi.commitment(id, record.scope_id, signal));
  const banks = useResource(can('bank_accounts','view') ? `treasury-banks:${id}` : null,
    (signal) => masterApi.list(id,'bank_account',signal));
  const bankId = record.payload.instrument_id ?? (source.data && 'bank_account_id' in source.data ? source.data.bank_account_id : null);
  const values: DetailValue[] = [
    [checkEvent ? 'شناسه چک' : 'مرجع قرارداد', source.data?.reference ?? '—', 'reference'],
    ...(bankId ? [['حساب بانکی', banks.data?.find((row) => row.id === bankId)?.name ?? '—', 'account']] as const : []),
    ...(record.kind === 'loan_payment' ? [
      ['شماره قسط', toPersianDigits(String(record.payload.installment_position)), 'reference'],
      ['اصل', formatOrderAmount(record.payload.principal_irr ?? '0'), 'amount'],
      ['سود', formatOrderAmount(record.payload.interest_irr ?? '0'), 'amount'],
      ['جریمه', formatOrderAmount(record.payload.penalty_irr ?? '0'), 'amount'],
    ] as const : []),
  ];
  return <TreasuryRecord label="مبلغ عملیات" amount={record.payload.amount_irr} fields={[...useOperationFields(record), ...values]} />;
}

function DocumentSummary({ record }: { record: TreasuryDocument }) {
  const { company: { company_id: id }, can } = useCompany();
  const kind = record.kind === 'cash_count' ? 'cash_box' : record.kind === 'bank_fee' ? 'bank_account' : 'employee';
  const permissionModule = kind === 'cash_box' ? 'cashboxes' : kind === 'bank_account' ? 'bank_accounts' : 'payroll';
  const scopes = useResource(can(permissionModule,'view') ? `treasury-scope:${id}:${kind}` : null, (signal) => masterApi.list(id, kind, signal));
  const instrumentKind = record.payload.instrument_kind;
  const instruments = useResource(instrumentKind && can(instrumentKind === 'cash_box' ? 'cashboxes' : 'bank_accounts','view') ?
    `cash-document-instrument:${id}:${instrumentKind}` : null, (signal) => masterApi.list(id, instrumentKind!, signal));
  const money = (value: string | null | undefined) => value == null ? 'ناموجود' : formatOrderAmount(value);
  const count = record.kind === 'cash_count';
  return <TreasuryRecord label={count ? 'مبلغ شمارش‌شده' : 'مبلغ'} amount={record.payload.amount_irr}
    details={count ? [
      ['ماندهٔ دفتر', money(record.payload.book_irr)],
      ['اختلاف شمارش و دفتر', money(record.payload.difference_irr)],
    ] : []} fields={[
      ...useOperationFields(record),
      [kind === 'employee' ? 'مسئول تنخواه' : count ? 'صندوق' : 'حساب', scopes.data?.find(row => row.id === record.scope_id)?.name ?? '—', 'person'],
      ...(instrumentKind ? [['بانک یا صندوق', instruments.data?.find(row => row.id === record.payload.instrument_id)?.name ?? '—', 'account'] as const] : []),
    ]}>
    {record.status === 'balanced' && <p className="text-sm text-success">شمارش با ماندهٔ دفتر برابر است.</p>}
    {record.kind === 'cash_count' && record.payload.difference_irr == null && <p className="text-sm text-warning">مقایسه با ماندهٔ دفتر در دسترس نیست.</p>}
  </TreasuryRecord>;
}

function PostingPanel({ record, onUpdated }: { record: TreasuryDocument; onUpdated: (record: TreasuryDocument) => void }) {
  const { company: { company_id: id }, can } = useCompany();
  const [account, setAccount] = useState('');
  const [confirm, setConfirm] = useState(false);
  const { busy, formError, reject, fieldErrors, submit, clearErrors } = useFormSubmit('cash-prep');
  const toast = useToast();
  const count = record.kind === 'cash_count';
  const difference = record.payload.difference_irr;
  const retired = record.kind.startsWith('petty_') || (record.kind === 'bank_fee' && !record.payload.transfer_id);
  const canPrepare = !retired && (record.status === 'recorded' || record.status === 'draft') && can('treasury_documents','create') && can('journals','create') && (!count || (difference != null && difference !== '0' && can('chart_of_accounts', 'view')));
  const accounts = useResource(count && canPrepare && can('chart_of_accounts','view') ? `treasury-chart:${id}` : null, (signal) => chartApi.accounts(id, { signal }));
  const adjustment = adjustmentAccounts(accounts.data ?? [], difference?.startsWith('-') ? 'debit' : 'credit');
  const canPost = !retired && record.status === 'draft' && record.journal_version != null && record.journal_digest != null &&
    can('treasury_documents','approve') && can('journals','approve') && can('journals','post');

  async function prepare() {
    if (count && !adjustment.some(row => row.id === account)) { reject({ counter_account_id: 'حساب تعدیل را انتخاب کنید.' }); return; }
    const result = await submit(() => treasuryDocumentsApi.prepare(id, record.id, {
      version: record.journal_version, ...(count ? { counter_account_id: account } : {}),
    }));
    if (result) { toast.success('پیش‌نویس سند آماده شد.'); setAccount(''); onUpdated(result); }
  }
  async function post() {
    if (record.journal_version === null || record.journal_digest === null) return;
    const result = await submit(() => treasuryDocumentsApi.post(id, record.id, { version: record.journal_version!, digest: record.journal_digest! }));
    if (result) { setConfirm(false); toast.success('سند ثبت قطعی شد.'); onUpdated(result); }
  }
  return <Panel className="grid gap-4">
    <PanelTitle>سند حسابداری</PanelTitle>
    {retired && (record.status === 'recorded' || record.status === 'draft') &&
      <p className="text-sm text-warning">ثبت این نوع عملیات متوقف شده است.</p>}
    {canPrepare && <div className="grid gap-3">
      {count && <SelectField id="cash-prep-counter_account_id" label="حساب تعدیل اختلاف" icon={detailIcon('account')} value={account} required placeholder={record.status === 'draft' ? 'انتخاب حساب برای تغییر پیش‌نویس' : 'انتخاب حساب'}
        options={adjustment.map((row) => ({ value: row.id, label: `${row.code} · ${row.title}` }))} onChange={(event) => setAccount(event.target.value)} error={fieldErrors.counter_account_id} />}
      {Boolean(accounts.error) && <FormMessage>{errorMessage(accounts.error)}</FormMessage>}
      {(record.status === 'recorded' || count) && <Button className="justify-self-start" variant={record.status === 'draft' ? 'soft' : 'primary'} icon={detailIcon('edit')}
        busy={busy && !confirm} disabled={accounts.loading || (count && record.status === 'draft' && !account)}
        onClick={prepare}>{record.status === 'draft' ? 'به‌روزرسانی پیش‌نویس' : 'آماده‌سازی پیش‌نویس'}</Button>}
    </div>}
    {record.journal_id ? <>
      <p className="text-sm text-muted">نسخهٔ {toPersianDigits(String(record.journal_version))}</p>
      <DocumentEntries entries={record.entries} />
      <ButtonLink icon={detailIcon('evidence')} variant="soft" className="justify-self-start" href={`/companies/${id}/journals/${record.journal_id}`}>مشاهدهٔ سند</ButtonLink>
    </> : !canPrepare && <p className="text-sm text-muted">سند در دسترس نیست.</p>}
    {canPost && <Button icon={detailIcon('status')} className="justify-self-start" disabled={busy || Boolean(account)} onClick={() => { clearErrors(); setConfirm(true); }}>تأیید و ثبت قطعی</Button>}
    {!confirm && <FormMessage>{formError}</FormMessage>}
    <DialogPresence>{confirm && <ConfirmDialog open busy={busy} title="تأیید ثبت قطعی سند" confirmLabel="ثبت قطعی"
      description={<><p>{record.reference} · نسخهٔ {toPersianDigits(String(record.journal_version))}</p><p>{formatDate(record.document_date)}</p></>}
      onCancel={() => { if (!busy) { setConfirm(false); clearErrors(); } }} onConfirm={post} error={formError} />}</DialogPresence>
  </Panel>;
}
