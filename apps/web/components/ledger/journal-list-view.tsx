'use client';

import { CoinsIcon } from '@solar-icons/react/line-duotone/coins';
import { DocumentsIcon as FilesIcon } from '@solar-icons/react/line-duotone/documents';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { VerifiedCheckIcon as SealCheckIcon } from '@solar-icons/react/line-duotone/verified-check';
import { NotebookBookmarkIcon as NotebookIcon } from '@solar-icons/react/bold-duotone/notebook-bookmark';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { useEffect, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import type { ColumnFilter } from '@/components/ui/table-data';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { journalPageSize as pageSize, journalsApi, type JournalStatus, type JournalSummary } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, kindLabel, unitLabel } from '@/lib/journal-format';
import { journalPostingAction } from './journal-posting-action';

export function JournalStatusBadge({ status }: { status: JournalStatus }) {
  return <Badge tone={status === 'posted' ? 'success' : 'neutral'}>{status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'}</Badge>;
}

export function JournalListView({ initial }: { initial?: { year?: number; rows: JournalSummary[] } }) {
  const { year, loading } = useCompanyPeriod();
  return <JournalList key={year ?? 'unselected'} year={year} periodLoading={loading} initial={initial?.year === year ? initial?.rows : undefined} />;
}

function JournalList({ year, periodLoading, initial }: {
  year?: number;
  periodLoading: boolean;
  initial?: JournalSummary[];
}) {
  const { company, can, access } = useCompany();
  const [status, setStatus] = useState<JournalStatus>();
  const [detail, setDetail] = useState<ColumnFilter>({ query: '' });
  const [page, setPage] = useState(0);
  const [searchText, setSearchText] = useState('');
  const [search, setSearch] = useState('');
  useEffect(() => {
    const timer = window.setTimeout(() => { setSearch(searchText.trim()); setPage(0); }, 250);
    return () => window.clearTimeout(timer);
  }, [searchText]);
  const companyId = company.company_id;
  const path = `/companies/${companyId}/journals`;
  const filters = {
    status, search: search || undefined, detail: detail.query.trim() || undefined,
    detail_exact: detail.operator === 'equals' ? true : undefined,
  };
  const result = useResource(periodLoading ? null : JSON.stringify(['journals', companyId, year, filters, page]), (signal) =>
    journalsApi.summaries(companyId, { year, ...filters, limit: pageSize + 1, offset: page * pageSize }, signal),
    initial,
  );
  const rows = result.data?.slice(0, pageSize);
  const canImport = can('journals', 'create');
  const canExport = can('journals', 'export');
  const canPost = can('journals', 'approve') && can('journals', 'post') && !result.error && searchText.trim() === search;
  const canReviewClosing = access?.branch_scope === 'all' && can('periods', 'view') &&
    can('payroll', 'view') && can('reports', 'view') && can('reconciliation', 'view');

  return (
    <>
      <PageHeader icon={<NotebookIcon size={24} />} title="اسناد حسابداری"
        actions={<>{can('journals','create')&&<ButtonLink href={`${path}/new`} variant="primary" icon={<PlusIcon aria-hidden size={18} />}>سند جدید</ButtonLink>}</>} />
      <TableToolbarScope><Panel aria-label="فهرست اسناد حسابداری" className="flex flex-col gap-4" aria-busy={result.loading}>
        {canImport || canExport ? (
          <TableExchange>
            {canImport ? (
              <>
                <WorkbookImportButton
                  kind="manual-journals"
                  label="ورود اسناد از اکسل"
                  title="ورود اسناد حسابداری از اکسل"
                  onConfirmed={result.reload}
                  renderResult={(item) => item.effects.map((effect) => (
                    <ButtonLink key={effect.id} href={`${path}/${effect.id}`}>مشاهدهٔ پیش‌نویس سند</ButtonLink>
                  ))}
                />
              </>
            ) : null}
            {canExport && !periodLoading && !result.loading && !result.error && searchText.trim() === search ? (
              <WorkbookExportLink companyId={companyId} kind="journals" filters={{
                ...filters, fiscal_year: year, detail_exact: filters.detail_exact ? 'true' : undefined,
              }} />
            ) : null}
          </TableExchange>
        ) : null}
        <Table stickyFirstColumn className="max-md:[&_tr>:first-child]:static" onBatchComplete={result.reload}
          caption="شماره، تاریخ، تفصیلی، مبلغ و وضعیت اسناد حسابداری"
          statistics={{ loading: periodLoading || result.loading || searchText.trim() !== search,
            error: result.error, metrics: [
              { label: 'تعداد اسناد', kind: 'count', icon: FilesIcon },
              { label: 'پیش‌نویس', kind: 'count', icon: PencilSimpleIcon, group: 'draft' },
              { label: 'ثبت قطعی', kind: 'count', icon: SealCheckIcon, group: 'posted' },
              { label: 'جمع بدهکار اسناد قطعی', kind: 'sum', icon: CoinsIcon, group: 'posted' },
            ] }}
          serverSearch={{ value: searchText, onChange: setSearchText }}
          serverFilters={{
            3: {
              condition: detail,
              onConditionChange: condition => { setDetail(condition); setPage(0); },
              validate: condition => condition.query.length > 240 ? 'حداکثر ۲۴۰ نویسه وارد کنید.' : undefined,
            },
            5: {
              value: status === 'posted' ? 'ثبت قطعی' : status === 'draft' ? 'پیش‌نویس' : '',
              options: ['پیش‌نویس', 'ثبت قطعی'],
              onChange: value => {
                setStatus(value === 'ثبت قطعی' ? 'posted' : value === 'پیش‌نویس' ? 'draft' : undefined);
                setPage(0);
              },
            },
          }}
          emptyContent={periodLoading || result.loading ? <SkeletonRows /> : result.error ? <ErrorState message={errorMessage(result.error)} /> : <EmptyState icon={<NotebookIcon size={40} />} title={year || status || search || filters.detail ? 'سندی با این فیلتر‌ها پیدا نشد' : 'هنوز سند حسابداری ثبت نشده است'} />}>
            <THead><tr><TH>شمارهٔ سند</TH><TH>تاریخ</TH><TH>نوع</TH><TH type="text">تفصیلی</TH><TH>جمع بدهکار</TH><TH>وضعیت</TH></tr></THead>
            <tbody>
              {(rows ?? []).map((row) => (
                <TR key={row.id} statistics={{ groups: [row.status], amountIrr: row.total_debit_irr }} detail={`${path}/${row.id}`}
                  batch={canPost && row.can_post && (row.kind !== 'closing' || canReviewClosing)
                    ? journalPostingAction(companyId, row) : undefined}>
                  <TD><Link className="inline-flex min-h-11 items-center whitespace-nowrap font-medium text-primary hover:underline max-sm:w-36 max-sm:whitespace-normal max-sm:wrap-anywhere"
                    href={`${path}/${row.id}`}><bdi dir="ltr">{row.number ?? row.provisional_number}</bdi></Link></TD>
                  <TD className="whitespace-nowrap">{formatDate(row.document_date)}</TD>
                  <TD className="whitespace-nowrap">{kindLabel[row.kind]}</TD>
                  <TD className="min-w-36 wrap-anywhere">{row.detail_labels?.join('، ') || '—'}</TD>
                  <TD className="whitespace-nowrap text-end">{formatJournalAmount(row.total_debit_irr, row.display_unit)} {unitLabel[row.display_unit]}</TD>
                  <TD value={row.status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'} className="whitespace-nowrap"><JournalStatusBadge status={row.status} /></TD>
                </TR>
              ))}
            </tbody>
          </Table>
        {result.data && (page > 0 || result.data.length > pageSize) ? (
          <nav aria-label="صفحات اسناد" className="mb-16 flex items-center justify-between gap-2">
            <Button disabled={!page} variant="secondary" onClick={() => setPage((value) => value - 1)}>قبلی</Button>
            <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
            <Button disabled={result.data.length <= pageSize} variant="secondary" onClick={() => setPage((value) => value + 1)}>بعدی</Button>
          </nav>
        ) : null}
      </Panel></TableToolbarScope>
    </>
  );
}
