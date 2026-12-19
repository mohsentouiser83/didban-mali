'use client';

import { ChartBarIcon } from '@phosphor-icons/react';
import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { StandardReportPanel } from '@/components/reports/standard-report-panel';
import { Button, ButtonLink } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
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
import { formatJournalAmount, journalDateInput, journalDateToIso, kindLabel, unitLabel } from '@/lib/journal-format';

type View = 'trial-balance' | 'journal-ledger' | 'dimension-balances';
type Account = { id: string; label: string };
const reportLabels = { 'trial-balance': 'تراز آزمایشی', 'journal-ledger': 'دفتر و گردش حساب', 'dimension-balances': 'مانده و گردش ابعاد' } satisfies Record<View, string>;
const dimensionLabels: Record<LedgerDimension, string> = {
  branch: 'شعبه', project: 'پروژه', cost_center: 'مرکز هزینه', sales_channel: 'کانال فروش',
};
const PAGE_SIZE = 50;

export function LedgerReportsView() {
  const { company, access, can } = useCompany();
  const { period, data: periods, select } = useCompanyPeriod();
  const id = company.company_id;
  const [basis, setBasis] = useState<LedgerBasis>();
  const [view, setView] = useState('trial-balance');
  const isLedgerView = Object.hasOwn(reportLabels, view);
  const catalog = useResource(`standard-report-catalog:${id}`, (signal) => standardReportsApi.catalog(id, signal));
  const [account, setAccount] = useState<Account>();
  const [branch, setBranch] = useState('');
  const [dimension, setDimension] = useState<LedgerDimension>('branch');
  const [page, setPage] = useState(0);
  const filters = basis ?? (period ? { fiscal_year: String(period.fiscal_year) } : undefined);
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

  const trial = useResource(view === 'trial-balance' && requestKey ? `trial:${id}:${requestKey}` : null, (signal) =>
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
  const exportFilters = !filters ? null : ledgerQuery(
    filters,
    view === 'journal-ledger' ? activityFilters : { ...branchFilters, ...(view === 'dimension-balances' ? { dimension } : {}) },
  );
  const scopeNotes = [
    data?.coverage_reasons.includes('branch_scope') ? 'فقط شعبه‌های مجاز در گزارش آمده‌اند.' : null,
    data?.coverage_reasons.includes('confidential_scope') ? 'پوشش اسناد محرمانه به مجوز مشاهدهٔ حقوق و دستمزد وابسته است.' : null,
    data?.coverage_reasons.includes('missing_period') ? 'بخشی از بازه، دورهٔ مالی تعریف‌شده ندارد.' : null,
  ].filter(Boolean);

  function selectView(next: string) {
    setView(next);
    setAccount(undefined);
    setPage(0);
  }

  return (
    <>
      <PageHeader icon={<ChartBarIcon size={24} weight="duotone" />} title="گزارش‌ها"
        actions={<>
          <ButtonLink href={`/companies/${id}/reports/financial-review`}>تحلیل مالی</ButtonLink>
          <ButtonLink href={`/companies/${id}/reports/studio`}>گزارش‌ساز</ButtonLink>
          {isLedgerView && can('reports', 'export') && data?.rows.length && exportFilters ? <>
            <ButtonLink href={`/api/companies/${id}/exports/${view}?${exportFilters}`} download prefetch={false}>خروجی اکسل</ButtonLink>
            <ButtonLink href={`/api/companies/${id}/exports/${view}?${exportFilters}&format=pdf`} download prefetch={false}>خروجی PDF</ButtonLink>
          </> : null}
        </>} />
      <Panel className="flex flex-col gap-4" aria-label="تنظیمات گزارش">
        <SelectField id="report-view" label="گزارش" value={view}
          options={Object.entries({ ...reportLabels, ...catalog.data }).map(([value, label]) => ({ value, label }))}
          onChange={(event) => selectView(event.target.value)} />
        {catalog.loading ? <p role="status" className="text-xs text-muted">در حال دریافت فهرست گزارش‌ها</p> : null}
        {catalog.error ? <ErrorState message={errorMessage(catalog.error)} action={<Button variant="secondary" onClick={catalog.reload}>تلاش مجدد</Button>} /> : null}
        {view === 'dimension-balances' ? <SelectField id="report-dimension" label="بُعد تحلیلی" value={dimension}
          options={Object.entries(dimensionLabels).map(([value, label]) => ({ value, label }))}
          onChange={(event) => setDimension(event.target.value as LedgerDimension)} /> : null}
        {view === 'journal-ledger' && accounts.data?.length ? (
          <SelectField id="report-account" label="حساب دفتر" value={account?.id ?? ''}
            options={[{ value: '', label: 'همهٔ حساب‌ها' }, ...accounts.data.map((item) => ({
              value: item.id, label: `${item.code} · ${item.title}`,
            }))]}
            onChange={(event) => {
              const next = accounts.data?.find((item) => item.id === event.target.value);
              setAccount(next ? { id: next.id, label: next.title } : undefined);
              setPage(0);
            }} />
        ) : null}
        {options?.length ? (
          <SelectField id="report-branch" label="شعبه" value={branch}
            options={[{ value: '', label: 'همهٔ شعبه‌های مجاز' }, ...options.map(({ id: value, name: label }) => ({ value, label }))]}
            onChange={(event) => { setBranch(event.target.value); setPage(0); }} />
        ) : null}
        {periods?.periods.length ? (
          <SelectField id="report-period" label="سال مالی" value={filters && 'fiscal_year' in filters ? filters.fiscal_year : ''}
            placeholder="بازهٔ دلخواه" options={periods.periods.map(({ fiscal_year }) => ({
              value: String(fiscal_year), label: toPersianDigits(String(fiscal_year)),
            }))}
            onChange={(event) => {
              const value = event.target.value;
              if (!value) return;
              setPage(0);
              select(Number(value));
              setBasis({ fiscal_year: value });
            }} />
        ) : null}
        <DateRangeForm key={filters && 'fiscal_year' in filters ? filters.fiscal_year : 'custom'}
          start={filters && 'start_date' in filters ? filters.start_date : period?.start_date}
          end={filters && 'end_date' in filters ? filters.end_date : period?.end_date}
          onRange={(range) => {
            setBasis(range);
            setPage(0);
          }} />
      </Panel>
      {!isLedgerView ? <StandardReportPanel kind={view} query={requestKey} /> : (
      <Panel className="flex flex-col gap-3" aria-label={reportLabels[view as View]} aria-busy={active.loading}>
        {account && view === 'journal-ledger' ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-medium">{account.label}</h2>
            <Button variant="secondary" onClick={() => { setAccount(undefined); setPage(0); }}>همهٔ حساب‌ها</Button>
          </div>
        ) : null}
        {data ? (
          <p className="text-sm text-muted">
            <time dateTime={data.start_date}>{formatDate(data.start_date)}</time> تا <time dateTime={data.end_date}>{formatDate(data.end_date)}</time>
            {' · '}{unitLabel[data.display_unit]}{' · '}نسخهٔ تنظیمات {toPersianDigits(String(data.settings_version))}
          </p>
        ) : null}
        {data?.coverage_limited ? <FormMessage tone="warning">{scopeNotes.join(' ') || 'پوشش گزارش محدود است.'}</FormMessage> : null}
        {active.loading ? <SkeletonRows /> : active.error ? <ErrorState message={errorMessage(active.error)} /> : !data?.rows.length ? (
          <EmptyState icon={<ChartBarIcon size={40} weight="duotone" />}
            title={filters ? 'گردشی برای این بازه ثبت نشده است' : 'بازهٔ گزارش را مشخص کنید'} />
        ) : (
          <>
            {view === 'trial-balance' && trial.data ? <TrialTable rows={trial.data.rows} unit={trial.data.display_unit}
              onAccount={(next) => { setAccount(next); setView('journal-ledger'); setPage(0); }} /> : null}
            {view === 'journal-ledger' && activity.data ? <ActivityTable rows={activity.data.rows.slice(0, PAGE_SIZE)}
              unit={activity.data.display_unit} companyPath={can('journals', 'view') ? `/companies/${id}/journals` : undefined} /> : null}
            {view === 'dimension-balances' && dimensions.data ? <DimensionsTable rows={dimensions.data.rows}
              unit={dimensions.data.display_unit} dimension={dimension} /> : null}
          </>
        )}
        {view === 'journal-ledger' && activity.data && (page || activity.data.rows.length > PAGE_SIZE) ? (
          <nav aria-label="صفحات گردش حساب" className="flex items-center justify-between gap-2">
            <Button disabled={!page} variant="secondary" onClick={() => setPage((value) => value - 1)}>قبلی</Button>
            <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
            <Button disabled={activity.data.rows.length <= PAGE_SIZE} variant="secondary" onClick={() => setPage((value) => value + 1)}>بعدی</Button>
          </nav>
        ) : null}
      </Panel>
      )}
    </>
  );
}

function DateRangeForm({ start, end, onRange }: { start?: string; end?: string; onRange: (basis: LedgerBasis) => void }) {
  const [from, setFrom] = useState(() => start ? journalDateInput(start) : '');
  const [to, setTo] = useState(() => end ? journalDateInput(end) : '');
  const { fieldErrors, reject, clearErrors } = useFormSubmit('report');

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const startDate = journalDateToIso(from);
    const endDate = journalDateToIso(to);
    if (!startDate) return reject({ start: 'تاریخ شروع شمسی را وارد کنید.' });
    if (!endDate || endDate < startDate) return reject({ end: 'تاریخ پایان معتبر و برابر یا بعد از تاریخ شروع باشد.' });
    clearErrors();
    onRange({ start_date: startDate, end_date: endDate });
  }

  return (
    <form noValidate onSubmit={apply} className="grid items-start gap-3 sm:grid-cols-[1fr_1fr_auto]">
      <TextField id="report-start" label="از تاریخ (شمسی)" ltr required value={from}
        onChange={(event) => setFrom(event.target.value)} error={fieldErrors.start} placeholder="۱۴۰۵/۰۱/۰۱" />
      <TextField id="report-end" label="تا تاریخ (شمسی)" ltr required value={to}
        onChange={(event) => setTo(event.target.value)} error={fieldErrors.end} placeholder="۱۴۰۵/۱۲/۲۹" />
      <Button type="submit" className="sm:mt-6" variant="secondary">اعمال بازه</Button>
    </form>
  );
}

function AmountCell({ amount, unit }: { amount: string; unit: DisplayUnit }) {
  return <TD className="whitespace-nowrap text-end">{formatJournalAmount(amount, unit)}</TD>;
}

function TrialTable({ rows, unit, onAccount }: { rows: LedgerTrialRow[]; unit: DisplayUnit; onAccount: (account: Account) => void }) {
  return (
    <Table stickyFirstColumn caption={`تراز آزمایشی به ${unitLabel[unit]}`}>
      <THead><tr><TH>حساب</TH><TH>اول دوره بدهکار</TH><TH>اول دوره بستانکار</TH><TH>گردش بدهکار</TH><TH>گردش بستانکار</TH>
        <TH>ماندهٔ بدهکار</TH><TH>ماندهٔ بستانکار</TH></tr></THead>
      <tbody>{rows.map((row) => (
        <TR key={row.account_id}>
          <TD className="min-w-40">
            <Button variant="soft" className="my-0.5 h-auto py-1 text-start" onClick={() => onAccount({ id: row.account_id, label: row.account_title })}>
              {row.account_title} <bdi className="font-mono text-xs">{row.account_code}</bdi>
            </Button>
            {row.is_memorandum ? <p className="text-xs text-muted">انتظامی</p> : null}
          </TD>
          {[row.opening_debit_irr, row.opening_credit_irr, row.debit_irr, row.credit_irr, row.closing_debit_irr, row.closing_credit_irr]
            .map((amount, index) => <AmountCell key={index} amount={amount} unit={unit} />)}
        </TR>
      ))}</tbody>
    </Table>
  );
}

function ActivityTable({ rows, unit, companyPath }: { rows: LedgerActivityRow[]; unit: DisplayUnit; companyPath?: string }) {
  return (
    <Table stickyFirstColumn caption={`دفتر و گردش حساب به ${unitLabel[unit]}`}>
      <THead><tr><TH>سند</TH><TH>تاریخ</TH><TH>حساب</TH><TH>بدهکار</TH><TH>بستانکار</TH><TH>شرح</TH></tr></THead>
      <tbody>{rows.map((row) => (
        <TR key={`${row.journal_id}:${row.position}`}>
          <TD className="whitespace-nowrap">
            {companyPath ? <Link className="inline-flex min-h-11 items-center text-primary hover:underline" href={`${companyPath}/${row.journal_id}`}><bdi>{row.number}</bdi></Link>
              : <bdi>{row.number}</bdi>}
            <span className="block text-xs text-muted">{kindLabel[row.kind]}</span>
          </TD>
          <TD className="whitespace-nowrap">{formatDate(row.document_date)}</TD>
          <TD className="min-w-32">{row.account_title} <bdi className="block font-mono text-xs text-muted">{row.account_code}</bdi></TD>
          <AmountCell amount={row.side === 'debit' ? row.amount_irr : '0'} unit={unit} />
          <AmountCell amount={row.side === 'credit' ? row.amount_irr : '0'} unit={unit} />
          <TD className="min-w-32 wrap-anywhere">{row.description}</TD>
        </TR>
      ))}</tbody>
    </Table>
  );
}

function DimensionsTable({ rows, unit, dimension }: { rows: LedgerDimensionRow[]; unit: DisplayUnit; dimension: LedgerDimension }) {
  return (
    <Table stickyFirstColumn caption={`گردش ${dimensionLabels[dimension]} به ${unitLabel[unit]}`}>
      <THead><tr><TH>{dimensionLabels[dimension]}</TH><TH>گردش بدهکار</TH><TH>گردش بستانکار</TH></tr></THead>
      <tbody>{rows.map((row) => (
        <TR key={row.dimension_id ?? 'unallocated'}>
          <TD>{row.dimension_label ?? 'تخصیص‌نیافته'}</TD>
          <AmountCell amount={row.debit_irr} unit={unit} />
          <AmountCell amount={row.credit_irr} unit={unit} />
        </TR>
      ))}</tbody>
    </Table>
  );
}
