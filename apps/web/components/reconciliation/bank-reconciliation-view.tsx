'use client';

import { TransferHorizontalIcon as ArrowsLeftRightIcon } from '@solar-icons/react/linear/transfer-horizontal';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { ContrastIcon as CircleHalfIcon } from '@solar-icons/react/line-duotone/contrast';
import { DangerCircleIcon as WarningCircleIcon } from '@solar-icons/react/line-duotone/danger-circle';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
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
import { DialogPresence } from '@/components/ui/dialog';

const labels: Record<BankLineStatus, string> = {
  unmatched: 'تطبیق‌نیافته', partial: 'تطبیق جزئی', matched: 'تطبیق کامل', explained: 'توضیح ثبت‌شده',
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
  const [creating, setCreating] = useState<"deposit"|"withdrawal"|null>(null);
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
  const accountOptions = (accounts.data ?? []).map(row => ({ id: row.id, label: `${row.name} · ${row.code}` }));
  const eligible = accounts.data?.filter((row) => row.is_active && row.currency_code === 'IRR') ?? [];
  const createAction = can('reconciliation', 'create') && eligible.length > 0
    ? <div className="flex flex-wrap gap-2"><Button icon={<PlusIcon size={18}/>} onClick={()=>setCreating("deposit")}>ثبت واریز بانکی</Button><Button icon={<PlusIcon size={18}/>} onClick={()=>setCreating("withdrawal")}>ثبت برداشت بانکی</Button></div> : null;

  return <>
    <PageHeader icon={<BankIcon size={24} />} title="مغایرت‌گیری بانکی"
      actions={<>{createAction}</>} />
    <TableToolbarScope><Panel className="flex flex-col gap-4">
      <TableExchange>{can('reconciliation', 'create') && <WorkbookImportButton kind="bank-statements" title="ورود صورت‌حساب" onConfirmed={records.reload} />}</TableExchange>
      {can('reconciliation','export') && (!through || iso) && !records.loading && !records.error && <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/reconciliation/bank-lines`} query={query}/></TableExchange>}
      {Boolean(accounts.error) && <ErrorState message={errorMessage(accounts.error)} action={<Button onClick={accounts.reload}>تلاش مجدد</Button>} />}
      <Table stickyFirstColumn caption="تراکنش‌های بانکی"
        statistics={{ loading: records.loading, error: records.error, metrics: [
          { label: 'تعداد تراکنش‌ها', kind: 'count', icon: ArrowsLeftRightIcon },
          { label: 'تطبیق کامل', kind: 'count', icon: CheckCircleIcon, group: 'matched' },
          { label: 'تطبیق‌نیافته', kind: 'count', icon: WarningCircleIcon, group: 'unmatched' },
          { label: 'تطبیق جزئی', kind: 'count', icon: CircleHalfIcon, group: 'partial' },
        ] }}
        serverFilters={{
          0: { value: accountOptions.find(row => row.id === account)?.label ?? '', options: accountOptions.map(row => row.label), onChange: value => setAccount(accountOptions.find(row => row.label === value)?.id ?? '') },
          1: { condition: { query: through, operator: 'max' }, maximumOnly: true, onConditionChange: filter => setThrough(filter.query), validate: filter => filter.query && !journalDateToIso(filter.query) ? 'تاریخ معتبر وارد کنید.' : undefined },
          6: { value: status ? labels[status as BankLineStatus] : '', options: Object.values(labels), onChange: value => setStatus(Object.entries(labels).find(([, label]) => label === value)?.[0] ?? '') },
        }} emptyContent={records.loading ? <SkeletonRows /> : records.error ? <ErrorState message={errorMessage(records.error)} action={<Button onClick={records.reload}>تلاش مجدد</Button>} /> : <EmptyState icon={<BankIcon size={40} />} title={account || status || through ? 'تراکنشی مطابق فیلتر نیست' : 'صورت‌حساب بانکی ثبت نشده است'}/> }>
          <THead><tr><TH type="options">حساب بانکی</TH><TH type="date">تاریخ</TH><TH>شناسه و شرح</TH><TH>مبلغ</TH><TH>تطبیق‌شده</TH><TH>مانده</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">بررسی</span></TH></tr></THead>
          <tbody>{(records.data ?? []).map((row) => <TR key={row.id} statistics={{ groups: [row.status] }}>
            <TD>{name(row.bank_account_id)}</TD><TD>{formatDate(row.value_date)}</TD>
            <TD><div>{row.description}</div><bdi className="text-xs text-muted">{row.external_id}</bdi></TD>
            <TD>{formatOrderAmount(row.amount_irr)}</TD><TD>{formatOrderAmount(row.matched_irr)}</TD>
            <TD>{formatOrderAmount(row.remaining_irr)}</TD><TD value={labels[row.status]}><BankLineBadge status={row.status} /></TD>
            <TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${name(row.bank_account_id)} ${row.description}`} actions={[{ id: 'details', label: "جزئیات", onSelect: () => setSelected(row) }]}/></TD>
          </TR>)}</tbody>
        </Table>
    </Panel></TableToolbarScope>
    <DialogPresence>{creating && <BankLineCreateDialog direction={creating} accounts={eligible} initialAccount={account} onClose={() => setCreating(null)}
      onSaved={() => { setCreating(null); records.reload(); }} />}</DialogPresence>
    {initialLine && !active && (line.loading ? <Panel><SkeletonRows rows={2}/></Panel> : line.error ? <ErrorState message={errorMessage(line.error)} action={<Button onClick={() => setInitialLine(null)}>بستن</Button>}/> : null)}
    <DialogPresence>{active && <BankLineReview key={active.id} record={active} accountName={name(active.bank_account_id)}
      onClose={() => { setSelected(null); setInitialLine(null); }} onUpdated={(row) => { setSelected(row); records.reload(); }} />}</DialogPresence>
  </>;
}
