'use client';

import { NotebookIcon, PlusIcon } from '@phosphor-icons/react';
import Link from 'next/link';
import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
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
  const { company, can } = useCompany();
  const { data: periods, select } = useCompanyPeriod();
  const [year, setYear] = useState<number>();
  const [status, setStatus] = useState<JournalStatus>();
  const [page, setPage] = useState(0);
  const companyId = company.company_id;
  const path = `/companies/${companyId}/journals`;
  const result = useResource(`journals:${companyId}:${year ?? ''}:${status ?? ''}:${page}`, (signal) =>
    journalsApi.list(companyId, { year, status, limit: pageSize + 1, offset: page * pageSize }, signal),
  );
  const rows = result.data?.slice(0, pageSize);
  const canImport = can('journals', 'import') && can('journals', 'create');
  const canExport = can('journals', 'export');

  return (
    <>
      <PageHeader icon={<NotebookIcon size={24} weight="duotone" />} title="اسناد حسابداری"
        actions={can('journals', 'create') ? (
          <ButtonLink href={`${path}/new`} variant="primary" icon={<PlusIcon aria-hidden size={18} />}>سند جدید</ButtonLink>
        ) : null} />
      <Panel aria-label="فهرست اسناد حسابداری" className="flex flex-col gap-4" aria-busy={result.loading}>
        {canImport || canExport ? (
          <div className="flex flex-wrap gap-2">
            {canImport ? (
              <WorkbookImportButton
                kind="opening-balances"
                title="ورود مانده‌های افتتاحیه از اکسل"
                onConfirmed={result.reload}
                renderResult={(item) => item.effects.map((effect) => (
                  <ButtonLink key={effect.id} href={`${path}/${effect.id}`}>مشاهدهٔ پیش‌نویس سند افتتاحیه</ButtonLink>
                ))}
              />
            ) : null}
            {canExport ? (
              <WorkbookExportLink companyId={companyId} kind="journals" filters={{ fiscal_year: year, status }} />
            ) : null}
          </div>
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          {periods?.periods.length ? (
            <SelectField id="journal-filter-year" label="سال مالی" value={year ? String(year) : ''}
              options={[{ value: '', label: 'همهٔ دوره‌ها' }, ...periods.periods.map((period) => ({
                value: String(period.fiscal_year), label: toPersianDigits(String(period.fiscal_year)),
              }))]}
              onChange={(event) => {
                const value = Number(event.target.value);
                setYear(value || undefined);
                select(value || periods.current_fiscal_year);
                setPage(0);
              }} />
          ) : null}
          <SelectField id="journal-filter-status" label="وضعیت" value={status ?? ''}
            options={[{ value: '', label: 'همهٔ وضعیت‌ها' }, { value: 'draft', label: 'پیش‌نویس' }, { value: 'posted', label: 'ثبت قطعی' }]}
            onChange={(event) => {
              const value = event.target.value;
              setStatus(value === 'posted' || value === 'draft' ? value : undefined);
              setPage(0);
            }} />
        </div>
        {result.loading ? <SkeletonRows /> : result.error ? <ErrorState message={errorMessage(result.error)} /> : rows?.length ? (
          <Table caption="شماره، تاریخ، مبلغ و وضعیت اسناد حسابداری">
            <THead><tr><TH>شمارهٔ سند</TH><TH>تاریخ</TH><TH>نوع</TH><TH>جمع بدهکار</TH><TH>وضعیت</TH></tr></THead>
            <tbody>
              {rows.map((row) => (
                <TR key={row.id}>
                  <TD><Link className="inline-flex min-h-11 items-center whitespace-nowrap font-medium text-primary hover:underline"
                    href={`${path}/${row.id}`}><bdi dir="ltr">{row.number ?? row.provisional_number}</bdi></Link></TD>
                  <TD className="whitespace-nowrap">{formatDate(row.document_date)}</TD>
                  <TD className="whitespace-nowrap">{kindLabel[row.kind]}</TD>
                  <TD className="whitespace-nowrap text-end">{formatJournalAmount(row.total_debit_irr, row.display_unit)} {unitLabel[row.display_unit]}</TD>
                  <TD className="whitespace-nowrap"><JournalStatusBadge status={row.status} /></TD>
                </TR>
              ))}
            </tbody>
          </Table>
        ) : (
          <EmptyState icon={<NotebookIcon size={40} weight="duotone" />}
            title={year || status ? 'سندی با این فیلترها پیدا نشد' : 'هنوز سند حسابداری ثبت نشده است'} />
        )}
        {result.data && (page > 0 || result.data.length > pageSize) ? (
          <nav aria-label="صفحات اسناد" className="flex items-center justify-between gap-2">
            <Button disabled={!page} variant="secondary" onClick={() => setPage((value) => value - 1)}>قبلی</Button>
            <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
            <Button disabled={result.data.length <= pageSize} variant="secondary" onClick={() => setPage((value) => value + 1)}>بعدی</Button>
          </nav>
        ) : null}
      </Panel>
    </>
  );
}
