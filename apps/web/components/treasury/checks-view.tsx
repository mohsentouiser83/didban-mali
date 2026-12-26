'use client';

import { RestartIcon as ArrowCounterClockwiseIcon } from '@solar-icons/react/linear/restart';
import { ArrowLeftDownIcon as ArrowDownLeftIcon } from '@solar-icons/react/linear/arrow-left-down';
import { ArrowRightUpIcon as ArrowUpRightIcon } from '@solar-icons/react/linear/arrow-right-up';
import { BanknoteIcon as MoneyIcon } from '@solar-icons/react/line-duotone/banknote';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { creditInstrumentsApi, type CheckStatus } from '@/lib/api/credit-instruments';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { CheckEntry } from './check-forms';
import { useCreditReferences } from './credit-controls';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';

export const checkStatusLabels: Record<CheckStatus,string> = { registered:'ثبت اولیه', outstanding:'وصول‌نشده', presented:'واگذار‌شده به بانک', cleared:'تسویه بانکی', returned:'برگشتی', cancelled:'باطل‌شده' };
export function CheckStatusBadge({ status }: { status: CheckStatus }) {
  return <Badge tone={status === 'cleared' ? 'success' : status === 'presented' || status === 'outstanding' ? 'warning' : 'neutral'}>{checkStatusLabels[status]}</Badge>;
}
export function ChecksView() {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [direction, setDirection] = useState('');
  const [from, setFrom] = useState('');
  const [through, setThrough] = useState('');
  const [page, setPage] = useState(0);
  const [creating, setCreating] = useState(false);
  const refs = useCreditReferences('');
  const base = `/companies/${id}/treasury`;
  const start = from ? journalDateToIso(from) : null, end = through ? journalDateToIso(through) : null;
  const valid = (!from || start) && (!through || end) && (!start || !end || start <= end);
  const query = new URLSearchParams({ offset: String(page*50), limit: '51' });
  if (direction) query.set('direction',direction);
  if (start) query.set('due_from',start);
  if (end) query.set('due_through',end);
  const result = useResource(valid ? `checks:${id}:${query}` : null, (signal) => creditInstrumentsApi.checks(id,query,signal));
  const canCreate = can('checks', 'create') && can('counterparties', 'view');
  if (creating && canCreate) return <CheckEntry onClose={() => setCreating(false)}
    onCreated={row => { setCreating(false); router.push(`${base}/checks/${row.id}`); }} />;
  return <>
    <PageHeader title="چک‌ها" icon={<MoneyIcon size={24} />} inlineActions
      actions={canCreate && <Button icon={<PlusIcon size={18}/>}
        onClick={() => setCreating(true)}>ثبت چک</Button>} />
    <TableToolbarScope>
      <Panel className="grid gap-4">
        {can('checks', 'create') && <TableExchange>
          <WorkbookImportButton kind="opening-checks" title="ورود چک‌های افتتاحیه" label="ورود چک‌های افتتاحیه از اکسل"
            onConfirmed={result.reload} renderResult={(item) => item.effects.map((effect) => (
              <ButtonLink key={effect.id} href={`${base}/checks/${effect.id}`}>مشاهدهٔ چک</ButtonLink>
            ))} />
        </TableExchange>}
        {can('treasury', 'export') && valid && <TableExchange>
          <TableDownloadLinks path={`/api/companies/${id}/exports/treasury/checks`}
            query={new URLSearchParams([...query].filter(([key]) => key !== 'limit' && key !== 'offset'))} />
        </TableExchange>}
        <Table stickyFirstColumn caption="چک‌ها"
          statistics={{ page: true, loading: result.loading, error: result.error, metrics: [
            { label: 'تعداد چک‌ها', kind: 'count', icon: MoneyIcon },
            { label: 'برگشتی', kind: 'count', icon: ArrowCounterClockwiseIcon, group: 'returned' },
            { label: 'مبلغ اسمی دریافتی', kind: 'sum', icon: ArrowDownLeftIcon, group: 'receipt' },
            { label: 'مبلغ اسمی پرداختی', kind: 'sum', icon: ArrowUpRightIcon, group: 'payment' },
          ] }}
          className="[&_table]:min-w-[700px]" serverFilters={{
          1: {
            value: direction === 'receipt' ? 'دریافتی' : direction === 'payment' ? 'پرداختی' : '',
            options: ['دریافتی', 'پرداختی'],
            onChange: value => {
              setDirection(value === 'دریافتی' ? 'receipt' : value === 'پرداختی' ? 'payment' : '');
              setPage(0);
            },
          },
          3: {
            condition: {
              query: from || through,
              through: from && through ? through : undefined,
              operator: from && through ? 'range' : from ? 'min' : through ? 'max' : 'equals',
            },
            onConditionChange: filter => {
              setFrom(filter.operator === 'max' ? '' : filter.query);
              setThrough(filter.operator === 'min' ? '' : filter.operator === 'range' ? filter.through ?? '' : filter.query);
              setPage(0);
            },
            validate: filter => {
              const first = filter.query ? journalDateToIso(filter.query) : null;
              const last = filter.through ? journalDateToIso(filter.through) : null;
              return filter.query && !first || filter.through && !last || first && last && first > last
                ? 'بازه سررسید معتبر وارد کنید.' : undefined;
            },
          },
        }} emptyContent={result.loading ? <SkeletonRows /> : result.error ? (
          <ErrorState message={errorMessage(result.error)} action={<Button onClick={result.reload}>تلاش مجدد</Button>} />
        ) : <EmptyState icon={<MoneyIcon size={40}/>} title="چکی در این فهرست ثبت نشده است" />}>
          <THead><tr><TH>شناسه چک</TH><TH>نوع</TH><TH>طرف حساب</TH><TH type="date">سررسید</TH><TH>مبلغ</TH><TH>وضعیت</TH></tr></THead>
          <tbody>
            {(result.data ?? []).slice(0, 50).map(row => (
              <TR key={row.id} statistics={{ groups: [row.direction, row.status], amountIrr: row.amount_irr }} detail={`${base}/checks/${row.id}`}>
                <TD><TableDataLink href={`${base}/checks/${row.id}`}>
                  {row.number ? <bdi dir="ltr">{row.number}</bdi> : row.reference}
                </TableDataLink></TD>
                <TD>{row.direction === 'receipt' ? 'دریافتی' : 'پرداختی'}</TD>
                <TD>{refs.parties.data?.find(p => p.id === row.counterparty_id)?.name ?? '—'}</TD>
                <TD>{formatDate(row.due_date)}</TD>
                <TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD>
                <TD value={checkStatusLabels[row.status]}><CheckStatusBadge status={row.status} /></TD>
              </TR>
            ))}
          </tbody>
        </Table>
        {(page > 0 || (result.data?.length ?? 0) > 50) && <nav className="flex justify-between">
          <Button variant="secondary" disabled={!page} onClick={() => setPage(page - 1)}>قبلی</Button>
          <Button variant="secondary" disabled={(result.data?.length ?? 0) <= 50} onClick={() => setPage(page + 1)}>بعدی</Button>
        </nav>}
      </Panel>
    </TableToolbarScope>
  </>;
}
