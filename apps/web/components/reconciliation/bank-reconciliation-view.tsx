'use client';

import { BankIcon, PlusIcon } from '@phosphor-icons/react';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { ReconciliationReportLinks } from './reconciliation-reports-view';
import { TextField } from '@/components/ui/field';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { reconciliationApi, type BankLine, type BankLineStatus } from '@/lib/api/reconciliation';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { BankLineCreateDialog } from './bank-line-create-dialog';
import { BankLineReview } from './bank-line-review';

const labels: Record<BankLineStatus, string> = {
  unmatched: 'تطبیق‌نیافته', partial: 'تطبیق جزئی', matched: 'تطبیق کامل', explained: 'توضیح ثبت شده',
};
export function BankLineBadge({ status }: { status: BankLineStatus }) {
  return <Badge tone={status === 'matched' ? 'success' : status === 'explained' ? 'neutral' : 'warning'}>{labels[status]}</Badge>;
}

export function BankReconciliationView() {
  const { company: { company_id: id }, can } = useCompany();
  const params = useSearchParams();
  const [account, setAccount] = useState(params.get('account') ?? '');
  const [through, setThrough] = useState(() => params.get('through') ? journalDateInput(params.get('through')!) : '');
  const iso = through ? journalDateToIso(through) : null;
  const [status, setStatus] = useState('');
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<BankLine | null>(null);
  const [initialLine, setInitialLine] = useState(params.get('line'));
  const line = useResource(initialLine ? `bank-line:${id}:${initialLine}` : null, signal => reconciliationApi.get(id, initialLine!, signal));
  const active = selected ?? line.data;
  const accounts = useResource(can('bank_accounts', 'view') ? `bank-accounts:${id}` : null,
    (signal) => masterApi.list(id, 'bank_account', signal));
  const query = new URLSearchParams();
  if (account) query.set('bank_account_id', account);
  if (status) query.set('status', status);
  if (iso) query.set('through_value_date', iso);
  const records = useResource(!through || iso ? `bank-lines:${id}:${query}` : null, (signal) => reconciliationApi.list(id, query, signal));
  const name = (key: string) => accounts.data?.find((row) => row.id === key)?.name ?? key;
  const eligible = accounts.data?.filter((row) => row.is_active && row.currency_code === 'IRR') ?? [];
  const createAction = can('reconciliation', 'create') && eligible.length > 0
    ? <Button icon={<PlusIcon size={18} />} onClick={() => setCreating(true)}>ثبت تراکنش بانکی</Button> : null;

  return <>
    <PageHeader icon={<BankIcon size={24} weight="duotone" />} title="مغایرت‌گیری بانکی"
      actions={<>{can('reconciliation', 'import') && <WorkbookImportButton kind="bank-statements" title="ورود صورت‌حساب" onConfirmed={records.reload} />}{createAction}</>} />
    <Panel className="flex flex-col gap-4">
      <ReconciliationReportLinks/>
      <div className="grid gap-3 sm:grid-cols-3">
        {accounts.data && <SelectField id="bank-filter" label="حساب بانکی" value={account}
          options={[{ value: '', label: 'همهٔ حساب‌ها' }, ...accounts.data.map((row) => ({ value: row.id, label: row.name }))]}
          onChange={(event) => setAccount(event.target.value)} />}
        <SelectField id="bank-status" label="وضعیت تطبیق" value={status}
          options={[{ value: '', label: 'همهٔ وضعیت‌ها' }, ...Object.entries(labels).map(([value, label]) => ({ value, label }))]}
          onChange={(event) => setStatus(event.target.value)} />
        <TextField id="bank-through" label="تا تاریخ ارزش (شمسی)" ltr value={through} error={through && !iso ? 'تاریخ معتبر وارد کنید.' : undefined} onChange={event => setThrough(event.target.value)}/>
      </div>
      {can('reconciliation','export') && (!through || iso) && !records.loading && !records.error && <div className="flex flex-wrap gap-2"><TableDownloadLinks path={`/api/companies/${id}/exports/reconciliation/bank-lines`} query={query}/></div>}
      {Boolean(accounts.error) && <ErrorState message={errorMessage(accounts.error)} action={<Button onClick={accounts.reload}>تلاش مجدد</Button>} />}
      {through && !iso ? null : records.loading ? <SkeletonRows /> : records.error ?
        <ErrorState message={errorMessage(records.error)} action={<Button onClick={records.reload}>تلاش مجدد</Button>} /> :
        !records.data?.length ? <EmptyState icon={<BankIcon size={32} />} title={account || status || through ? 'تراکنشی مطابق فیلتر نیست' : 'صورت‌حساب بانکی ثبت نشده است'}
          action={account || status || through ? <Button variant="secondary" onClick={() => { setAccount(''); setStatus(''); setThrough(''); }}>پاک کردن فیلترها</Button> : createAction} /> :
        <Table stickyFirstColumn caption="تراکنش‌های بانکی">
          <THead><tr><TH>حساب بانکی</TH><TH>تاریخ</TH><TH>شناسه و شرح</TH><TH>مبلغ</TH><TH>تطبیق‌شده</TH><TH>مانده</TH><TH>وضعیت</TH><TH>بررسی</TH></tr></THead>
          <tbody>{records.data.map((row) => <TR key={row.id}>
            <TD>{name(row.bank_account_id)}</TD><TD>{formatDate(row.value_date)}</TD>
            <TD><div>{row.description}</div><bdi className="text-xs text-muted">{row.external_id}</bdi></TD>
            <TD>{formatOrderAmount(row.amount_irr)}</TD><TD>{formatOrderAmount(row.matched_irr)}</TD>
            <TD>{formatOrderAmount(row.remaining_irr)}</TD><TD><BankLineBadge status={row.status} /></TD>
            <TD><Button variant="ghost" onClick={() => setSelected(row)}>جزئیات</Button></TD>
          </TR>)}</tbody>
        </Table>}
    </Panel>
    {creating && <BankLineCreateDialog accounts={eligible} initialAccount={account} onClose={() => setCreating(false)}
      onSaved={() => { setCreating(false); records.reload(); }} />}
    {initialLine && !active && (line.loading ? <Panel><SkeletonRows rows={2}/></Panel> : line.error ? <ErrorState message={errorMessage(line.error)} action={<Button onClick={() => setInitialLine(null)}>بستن</Button>}/> : null)}
    {active && <BankLineReview key={active.id} record={active} accountName={name(active.bank_account_id)}
      onClose={() => { setSelected(null); setInitialLine(null); }} onUpdated={(row) => { setSelected(row); records.reload(); }} />}
  </>;
}
