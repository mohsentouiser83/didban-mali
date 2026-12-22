'use client';

import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useState, type ComponentProps } from 'react';

import { StandardReportPanel } from '@/components/reports/standard-report-panel';
import { Button } from '@/components/ui/button';
import { FormMessage } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { CompactSelect } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useReportRange } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import type { DisplayUnit } from '@/lib/api/company';
import {
  journalsApi, ledgerQuery, type LedgerActivityRow, type LedgerBasis, type LedgerDimension,
  type LedgerDimensionRow, type LedgerTrialRow,
} from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { standardReportsApi } from '@/lib/api/standard-reports';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, kindLabel, unitLabel } from '@/lib/journal-format';

type View = 'trial-balance' | 'journal-ledger' | 'dimension-balances';
type Account = { id: string; label: string };
const reportLabels = { 'trial-balance': 'تراز آزمایشی', 'journal-ledger': 'دفتر و گردش حساب', 'dimension-balances': 'مانده و گردش ابعاد' } satisfies Record<View, string>;
const dimensionLabels: Record<LedgerDimension, string> = {
  branch: 'شعبه', project: 'پروژه', cost_center: 'مرکز هزینه', sales_channel: 'کانال فروش',
};
const PAGE_SIZE = 50;

export function LedgerReportsView({report}: {report?: string}) {
  const { period } = useCompanyPeriod();
  return <LedgerReports key={period?.fiscal_year ?? "unselected"} report={report} />;
}

function LedgerReports({report}: {report?: string}) {
  const { company, access, can } = useCompany();
  const { period } = useCompanyPeriod();
  const id = company.company_id;
  const { explicit } = useReportRange();
  const view = report ?? 'trial-balance';
  const router = useRouter();
  const params = useSearchParams();
  const isLedgerView = Object.hasOwn(reportLabels, view);
  const catalog = useResource(`standard-report-catalog:${id}`, (signal) => standardReportsApi.catalog(id, signal));
  const linkedAccount = params.get('account_id');
  const [account, setAccount] = useState<Account|undefined>(linkedAccount ? {id:linkedAccount,label:''} : undefined);
  const [branch, setBranch] = useState(params.get('branch_id') ?? '');
  const [dimension, setDimension] = useState<LedgerDimension>('branch');
  const [page, setPage] = useState(0);
  const rangeKey = JSON.stringify(explicit);
  const [pageRange, setPageRange] = useState(rangeKey);
  if (pageRange !== rangeKey) { setPageRange(rangeKey); setPage(0); }
  const filters: LedgerBasis | undefined = explicit ?? (period ? { fiscal_year: String(period.fiscal_year) } : undefined);
  const branchFilters: Record<string, string> = branch ? { branch_id: branch } : {};
  const activityFilters: Record<string, string> = { ...branchFilters, ...(account ? { account_id: account.id } : {}) };
  const requestKey = filters ? ledgerQuery(filters, branchFilters) : null;
  const accounts = useResource(view === 'journal-ledger' && can('chart_of_accounts', 'view') ? `report-accounts:${id}` : null,
    (signal) => chartApi.accounts(id, { signal }),
  );
  const branches = useResource(can('branches', 'view') ? `report-branches:${id}` : null,
    (signal) => accessApi.listBranches(id, { signal }),
  );
  const options = branches.data?.filter((item) => access?.branch_scope !== 'selected' || access.branch_ids.includes(item.id));

  const trial = useResource(report && view === 'trial-balance' && requestKey ? `trial:${id}:${requestKey}` : null, (signal) =>
    journalsApi.trialBalance(id, filters!, branchFilters, signal),
  );
  const activity = useResource(view === 'journal-ledger' && requestKey
    ? `activity:${id}:${requestKey}:${account?.id ?? ''}:${page}` : null, (signal) =>
    journalsApi.activity(id, filters!, { ...activityFilters, offset: String(page * PAGE_SIZE), limit: String(PAGE_SIZE + 1) }, signal),
  );
  const dimensions = useResource(view === 'dimension-balances' && requestKey ? `dimensions:${id}:${requestKey}:${dimension}` : null, (signal) =>
    journalsApi.dimensions(id, filters!, dimension, branchFilters, signal),
  );
  const active = view === 'trial-balance' ? trial : view === 'journal-ledger' ? activity : dimensions;
  const data = active.data;
  const accountOptions = (accounts.data ?? []).map(row => ({ id: row.id, label: `${row.code} · ${row.title}` }));
  const branchOptions = (options ?? []).map(row => ({ id: row.id, label: `${row.code} · ${row.name}` }));
  const accountLabel = (id: string) => accountOptions.find(row => row.id === id)?.label ?? id;
  const branchLabel = (id: string | null) => id ? branchOptions.find(row => row.id === id)?.label ?? id : 'بدون شعبه';
  const branchFilter = { value: branch ? branchLabel(branch) : '', options: [...new Set([...branchOptions.map(row => row.label), ...(branch ? [branchLabel(branch)] : [])])],
    onChange: (label: string) => { setBranch(branchOptions.find(row => row.label === label)?.id ?? (branch && label === branchLabel(branch) ? branch : '')); setPage(0); } };
  const activityColumnFilters: NonNullable<ComponentProps<typeof Table>['serverFilters']> = {
    2: { value: account ? accountLabel(account.id) : '', options: [...new Set([...accountOptions.map(row => row.label), ...(account ? [accountLabel(account.id)] : [])])],
      onChange: label => { const selected = accountOptions.find(row => row.label === label); setAccount(selected ?? (account && label === accountLabel(account.id) ? account : undefined)); setPage(0); } },
  };
  if (branchFilter.options.length) activityColumnFilters[3] = branchFilter;
  const exportFilters = !filters ? null : ledgerQuery(
    filters,
    view === 'journal-ledger' ? activityFilters : { ...branchFilters, ...(view === 'dimension-balances' ? { dimension } : {}) },
  );
  const scopeNotes = [
    data?.coverage_reasons.includes('branch_scope') ? 'فقط شعبه‌های مجاز در گزارش آمده‌اند.' : null,
    data?.coverage_reasons.includes('confidential_scope') ? 'پوشش اسناد محرمانه به مجوز مشاهدهٔ حقوق و دستمزد وابسته است.' : null,
    data?.coverage_reasons.includes('missing_period') ? 'بخشی از بازه، دورهٔ مالی تعریف‌شده ندارد.' : null,
  ].filter(Boolean);

  const reportOptions = Object.entries({...reportLabels, ...catalog.data});
  const base = `/companies/${id}/reports`;

  return (
    <>
      <PageHeader icon={<ChartBarIcon size={24} weight="duotone" />} title={reportOptions.find(([value])=>value===view)?.[1] ?? "گزارش"}
        actions={<>
        {view === 'dimension-balances' ? <CompactSelect className="w-full sm:w-48" id="report-dimension" label="بُعد تحلیلی" value={dimension}
          options={Object.entries(dimensionLabels).map(([value, label]) => ({ value, label }))}
          onChange={(event) => setDimension(event.target.value as LedgerDimension)} /> : null}
        {view !== 'journal-ledger' && !(view === 'dimension-balances' && dimension === 'branch') && options?.length ? (
          <CompactSelect className="w-full sm:w-48" id="report-branch" label="شعبه" value={branch}
            options={[{ value: '', label: 'همهٔ شعبه‌های مجاز' }, ...options.map(({ id: value, name: label }) => ({ value, label }))]}
            onChange={(event) => { setBranch(event.target.value); setPage(0); }} />
        ) : null}

        </>} />
        {catalog.loading ? <p role="status" className="text-xs text-muted">در حال دریافت فهرست گزارش‌ها</p> : null}
        {catalog.error ? <ErrorState message={errorMessage(catalog.error)} action={<Button variant="secondary" onClick={catalog.reload}>تلاش مجدد</Button>} /> : null}
      {!isLedgerView ? (catalog.data && Object.hasOwn(catalog.data, view) ? <StandardReportPanel kind={view} query={requestKey} /> : !catalog.loading && !catalog.error ? <ErrorState message="گزارش قابل دسترسی نیست."/> : null) : (
      <TableToolbarScope><Panel className="flex flex-col gap-3" aria-label={reportLabels[view as View]} aria-busy={active.loading}>
        {can('reports', 'export') && !active.loading && !active.error && data?.rows.length && exportFilters ? <TableExchange>
          <TableDownloadLinks path={`/api/companies/${id}/exports/${view}`} query={new URLSearchParams(exportFilters)} label="گزارش"/>
        </TableExchange> : null}
        {data ? (
          <p className="text-sm text-muted">
            <time dateTime={data.start_date}>{formatDate(data.start_date)}</time> تا <time dateTime={data.end_date}>{formatDate(data.end_date)}</time>
            {' · '}{unitLabel[data.display_unit]}{' · '}نسخهٔ تنظیمات {toPersianDigits(String(data.settings_version))}
          </p>
        ) : null}
        {data?.coverage_limited ? <FormMessage tone="warning">{scopeNotes.join(' ') || 'پوشش گزارش محدود است.'}</FormMessage> : null}
        {active.loading ? <SkeletonRows /> : active.error ? <ErrorState message={errorMessage(active.error)} /> : !data ? (
          <EmptyState icon={<ChartBarIcon size={40} weight="duotone" />}
            title={filters ? 'گردشی برای این بازه ثبت نشده است' : 'بازهٔ گزارش را مشخص کنید'} />
        ) : (
          <>
            {view === 'trial-balance' && trial.data ? <TrialTable rows={trial.data.rows} unit={trial.data.display_unit}
              onAccount={(next) => { const query=new URLSearchParams(params.toString());query.set('account_id',next.id);if(branch)query.set('branch_id',branch);else query.delete('branch_id');router.push(`${base}/standard/journal-ledger?${query}`); }} /> : null}
            {view === 'journal-ledger' && activity.data ? <ActivityTable rows={activity.data.rows.slice(0, PAGE_SIZE)}
              unit={activity.data.display_unit} branchLabel={branchLabel} serverFilters={activityColumnFilters} companyPath={can('journals', 'view') ? `/companies/${id}/journals` : undefined} /> : null}
            {view === 'dimension-balances' && dimensions.data ? <DimensionsTable rows={dimensions.data.rows}
              unit={dimensions.data.display_unit} dimension={dimension} serverFilters={dimension === 'branch' && branchFilter.options.length ? {0: branchFilter} : undefined} /> : null}
          </>
        )}
        {view === 'journal-ledger' && activity.data && (page || activity.data.rows.length > PAGE_SIZE) ? (
          <nav aria-label="صفحات گردش حساب" className="flex items-center justify-between gap-2">
            <Button disabled={!page} variant="secondary" onClick={() => setPage((value) => value - 1)}>قبلی</Button>
            <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
            <Button disabled={activity.data.rows.length <= PAGE_SIZE} variant="secondary" onClick={() => setPage((value) => value + 1)}>بعدی</Button>
          </nav>
        ) : null}
      </Panel></TableToolbarScope>
      )}
    </>
  );
}

function TrialTable({ rows, unit, onAccount }: { rows: LedgerTrialRow[]; unit: DisplayUnit; onAccount: (account: Account) => void }) {
  return (
    <Table stickyFirstColumn caption={`تراز آزمایشی به ${unitLabel[unit]}`} emptyContent={<EmptyState icon={<ChartBarIcon size={40} weight="duotone" />} title="گردشی برای این بازه ثبت نشده است" />}>
      <THead><tr><TH>حساب</TH><TH>اول دوره بدهکار</TH><TH>اول دوره بستانکار</TH><TH>گردش بدهکار</TH><TH>گردش بستانکار</TH>
        <TH>ماندهٔ بدهکار</TH><TH>ماندهٔ بستانکار</TH></tr></THead>
      <tbody>{rows.map((row) => (
        <TR key={row.account_id}>
          <TD className="min-w-40">
            <TableDataButton className="my-0.5 h-auto py-1 text-start" onClick={() => onAccount({ id: row.account_id, label: row.account_title })}>
              {row.account_title} <bdi className="font-mono text-xs">{row.account_code}</bdi>
            </TableDataButton>
            {row.is_memorandum ? <p className="text-xs text-muted">انتظامی</p> : null}
          </TD>
          {[row.opening_debit_irr, row.opening_credit_irr, row.debit_irr, row.credit_irr, row.closing_debit_irr, row.closing_credit_irr]
            .map((amount, index) => <TD key={index} className="whitespace-nowrap text-end">{formatJournalAmount(amount, unit)}</TD>)}
        </TR>
      ))}</tbody>
    </Table>
  );
}

function ActivityTable({ rows, unit, companyPath, branchLabel, serverFilters }: { rows: LedgerActivityRow[]; unit: DisplayUnit; companyPath?: string; branchLabel: (id: string | null) => string; serverFilters: ComponentProps<typeof Table>['serverFilters'] }) {
  return (
    <Table stickyFirstColumn serverFilters={serverFilters} caption={`دفتر و گردش حساب به ${unitLabel[unit]}`} emptyContent={<EmptyState icon={<ChartBarIcon size={40} weight="duotone" />} title="گردشی برای این بازه ثبت نشده است" />}>
      <THead><tr><TH>سند</TH><TH>تاریخ</TH><TH type="options">حساب</TH><TH type="options">شعبه</TH><TH>بدهکار</TH><TH>بستانکار</TH><TH>شرح</TH></tr></THead>
      <tbody>{rows.map((row) => (
        <TR key={`${row.journal_id}:${row.position}`}>
          <TD className="whitespace-nowrap">
            {companyPath ? <Link className="inline-flex min-h-11 items-center text-primary hover:underline" href={`${companyPath}/${row.journal_id}`}><bdi>{row.number}</bdi></Link>
              : <bdi>{row.number}</bdi>}
            <span className="block text-xs text-muted">{kindLabel[row.kind]}</span>
          </TD>
          <TD className="whitespace-nowrap">{formatDate(row.document_date)}</TD>
          <TD className="min-w-32" value={`${row.account_code} · ${row.account_title}`}>{row.account_title} <bdi className="block font-mono text-xs text-muted">{row.account_code}</bdi></TD>
          <TD>{branchLabel(row.branch_id)}</TD>
          <TD className="whitespace-nowrap text-end">{formatJournalAmount(row.side === 'debit' ? row.amount_irr : '0', unit)}</TD>
          <TD className="whitespace-nowrap text-end">{formatJournalAmount(row.side === 'credit' ? row.amount_irr : '0', unit)}</TD>
          <TD className="min-w-32 wrap-anywhere">{row.description}</TD>
        </TR>
      ))}</tbody>
    </Table>
  );
}

function DimensionsTable({ rows, unit, dimension, serverFilters }: { rows: LedgerDimensionRow[]; unit: DisplayUnit; dimension: LedgerDimension; serverFilters?: ComponentProps<typeof Table>['serverFilters'] }) {
  return (
    <Table stickyFirstColumn serverFilters={serverFilters} caption={`گردش ${dimensionLabels[dimension]} به ${unitLabel[unit]}`} emptyContent={<EmptyState icon={<ChartBarIcon size={40} weight="duotone" />} title="گردشی برای این بازه ثبت نشده است" />}>
      <THead><tr><TH>{dimensionLabels[dimension]}</TH><TH>گردش بدهکار</TH><TH>گردش بستانکار</TH></tr></THead>
      <tbody>{rows.map((row) => (
        <TR key={row.dimension_id ?? 'unallocated'}>
          <TD>{row.dimension_label ?? 'تخصیص‌نیافته'}</TD>
          <TD className="whitespace-nowrap text-end">{formatJournalAmount(row.debit_irr, unit)}</TD>
          <TD className="whitespace-nowrap text-end">{formatJournalAmount(row.credit_irr, unit)}</TD>
        </TR>
      ))}</tbody>
    </Table>
  );
}
