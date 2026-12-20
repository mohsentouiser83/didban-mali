'use client';

import { NotebookIcon } from '@phosphor-icons/react/dist/csr/Notebook';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import Link from 'next/link';
import { useEffect, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { journalsApi, type JournalStatus } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, kindLabel, unitLabel } from '@/lib/journal-format';

const pageSize = 25;

export function JournalStatusBadge({ status }: { status: JournalStatus }) {
  return <Badge tone={status === 'posted' ? 'success' : 'neutral'}>{status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'}</Badge>;
}

export function JournalListView() {
  const { year, loading } = useCompanyPeriod();
  return <JournalList key={year ?? 'unselected'} year={year} periodLoading={loading} />;
}

function JournalList({ year, periodLoading }: { year?: number; periodLoading: boolean }) {
  const { company, can } = useCompany();
  const [status, setStatus] = useState<JournalStatus>();
  const [page, setPage] = useState(0);
  const [searchText, setSearchText] = useState('');
  const [search, setSearch] = useState('');
  useEffect(() => {
    const timer = window.setTimeout(() => { setSearch(searchText.trim()); setPage(0); }, 250);
    return () => window.clearTimeout(timer);
  }, [searchText]);
  const companyId = company.company_id;
  const path = `/companies/${companyId}/journals`;
  const result = useResource(periodLoading ? null : `journals:${companyId}:${year ?? ''}:${status ?? ''}:${search}:${page}`, (signal) =>
    journalsApi.list(companyId, { year, status, search, limit: pageSize + 1, offset: page * pageSize }, signal),
  );
  const rows = result.data?.slice(0, pageSize);
  const canImport = can('journals', 'import') && can('journals', 'create');
  const canExport = can('journals', 'export');

  return (
    <>
      <PageHeader icon={<NotebookIcon size={24} weight="duotone" />} title="اسناد حسابداری"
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
                <WorkbookImportButton
                  kind="opening-balances"
                  label="ورود مانده افتتاحیه از اکسل"
                  title="ورود مانده‌های افتتاحیه از اکسل"
                  onConfirmed={result.reload}
                  renderResult={(item) => item.effects.map((effect) => (
                    <ButtonLink key={effect.id} href={`${path}/${effect.id}`}>مشاهدهٔ پیش‌نویس سند افتتاحیه</ButtonLink>
                  ))}
                />
              </>
            ) : null}
            {canExport && !periodLoading && !result.loading && !result.error && searchText.trim() === search ? (
              <WorkbookExportLink companyId={companyId} kind="journals" filters={{ fiscal_year: year, status, search: search || undefined }} />
            ) : null}
          </TableExchange>
        ) : null}
        <Table stickyFirstColumn caption="شماره، تاریخ، مبلغ و وضعیت اسناد حسابداری"
          serverSearch={{ value: searchText, onChange: setSearchText }}
          serverFilters={{ 4: { value: status === 'posted' ? 'ثبت قطعی' : status === 'draft' ? 'پیش‌نویس' : '', options: ['پیش‌نویس', 'ثبت قطعی'], onChange: value => { setStatus(value === 'ثبت قطعی' ? 'posted' : value === 'پیش‌نویس' ? 'draft' : undefined); setPage(0); } } }}
          emptyContent={periodLoading || result.loading ? <SkeletonRows /> : result.error ? <ErrorState message={errorMessage(result.error)} /> : <EmptyState icon={<NotebookIcon size={40} weight="duotone" />} title={year || status || search ? 'سندی با این فیلتر‌ها پیدا نشد' : 'هنوز سند حسابداری ثبت نشده است'} />}>
            <THead><tr><TH>شمارهٔ سند</TH><TH>تاریخ</TH><TH>نوع</TH><TH>جمع بدهکار</TH><TH>وضعیت</TH></tr></THead>
            <tbody>
              {(rows ?? []).map((row) => (
                <TR key={row.id}>
                  <TD><Link className="inline-flex min-h-11 items-center whitespace-nowrap font-medium text-primary hover:underline"
                    href={`${path}/${row.id}`}><bdi dir="ltr">{row.number ?? row.provisional_number}</bdi></Link></TD>
                  <TD className="whitespace-nowrap">{formatDate(row.document_date)}</TD>
                  <TD className="whitespace-nowrap">{kindLabel[row.kind]}</TD>
                  <TD className="whitespace-nowrap text-end">{formatJournalAmount(row.total_debit_irr, row.display_unit)} {unitLabel[row.display_unit]}</TD>
                  <TD value={row.status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'} className="whitespace-nowrap"><JournalStatusBadge status={row.status} /></TD>
                </TR>
              ))}
            </tbody>
          </Table>
        {result.data && (page > 0 || result.data.length > pageSize) ? (
          <nav aria-label="صفحات اسناد" className="flex items-center justify-between gap-2">
            <Button disabled={!page} variant="secondary" onClick={() => setPage((value) => value - 1)}>قبلی</Button>
            <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
            <Button disabled={result.data.length <= pageSize} variant="secondary" onClick={() => setPage((value) => value + 1)}>بعدی</Button>
          </nav>
        ) : null}
      </Panel></TableToolbarScope>
    </>
  );
}
