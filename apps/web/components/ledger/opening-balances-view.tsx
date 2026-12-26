'use client';

import { ArrowLeftDownIcon as ArrowDownLeftIcon } from '@solar-icons/react/linear/arrow-left-down';
import { ArrowRightUpIcon as ArrowUpRightIcon } from '@solar-icons/react/linear/arrow-right-up';
import { ListUnorderedIcon as ListBulletsIcon } from '@solar-icons/react/linear/list-unordered';
import { UsersGroupTwoRoundedIcon as UsersIcon } from '@solar-icons/react/line-duotone/users-group-two-rounded';
import { NotebookBookmarkIcon as NotebookIcon } from '@solar-icons/react/bold-duotone/notebook-bookmark';
import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';

import { JournalEditorView } from '@/components/ledger/journal-editor-view';
import { Button, ButtonLink } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { journalsApi, type OpeningReviewRow } from '@/lib/api/journals';
import { masterDataKind } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import type { FiscalPeriod } from '@/lib/api/periods';
import { formatJournalAmount } from '@/lib/journal-format';
import { formatDate, toPersianDigits } from '@/lib/format';

const fieldLabels = { receivable_irr: 'طلب ما', payable_irr: 'بدهی ما' };
const issueLabels = {
  inactive: 'رکورد غیرفعال است',
  mapping: 'حساب معین یا تفصیلی مرتبط تنظیم نشده است',
};

export function OpeningBalancesView() {
  const { can, company } = useCompany();
  const { period, loading, error, reload } = useCompanyPeriod();
  return <>
    <PageHeader icon={<NotebookIcon size={24} />} title="استقرار اول دوره" />
    {!can('journals', 'create') ? <ErrorState message="مجوز تهیهٔ سند افتتاحیه را ندارید." />
      : loading ? <Panel><SkeletonRows rows={5} /></Panel>
      : period ? <PeriodOpening key={period.fiscal_year} period={period} />
      : <Panel>{error ? <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} /> :
        <EmptyState title={can('periods', 'view') ? 'سال مالی شروع کار را تعریف یا انتخاب کنید.' : 'برای انتخاب سال مالی به مجوز مشاهدهٔ دوره‌ها نیاز دارید.'}
          action={can('periods', 'view') ? <ButtonLink href={`/companies/${company.company_id}/settings/periods`}>دوره‌های مالی</ButtonLink> : undefined} />}
      </Panel>}
  </>;
}

function PeriodOpening({ period }: { period: FiscalPeriod }) {
  const { company, access } = useCompany();
  const base = `/companies/${company.company_id}`;
  const router = useRouter();
  const [requestKey, setRequestKey] = useState<string>();
  const form = useFormSubmit('zero-opening');
  const review = useResource(`opening-review:${company.company_id}:${period.fiscal_year}`,
    signal => journalsApi.openingInputs(company.company_id, period.fiscal_year, signal));
  const result = review.data;
  if (!result && review.loading) return <Panel><SkeletonRows rows={4} /></Panel>;
  if (!result) return <Panel><ErrorState message={errorMessage(review.error)}
    action={<Button onClick={review.reload}>بارگیری دوبارهٔ مانده‌ها</Button>} /></Panel>;
  const sourceRows = result.rows.filter(row => row.amount_irr !== '0');
  const issues = sourceRows.filter(row => row.issue).length;
  const count = (value: number) => toPersianDigits(String(value));
  const pending = review.loading || Boolean(review.error);
  const allowZero = access?.branch_scope === 'all' && !sourceRows.length && !result.limited && !pending;

  return <>
    <Panel className="grid min-w-0 gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-medium">افتتاحیهٔ {formatDate(period.start_date)}</h2>
        {result.editable && <div className="flex flex-wrap items-center gap-2">
          <Button variant="soft" onClick={() => {
            const lines = document.getElementById('journal-lines');
            (lines?.querySelector<HTMLElement>('[role="combobox"]') ?? lines)?.focus();
          }}>
            ورود دستی
          </Button>
          <WorkbookImportButton
            kind="opening-balances" title="ورود مانده‌های افتتاحیه از اکسل" label="ورود از اکسل" showLabel
            onConfirmed={item => {
              const effect = item.effects.find(row => row.resource === 'journal');
              if (effect) router.push(`${base}/journals/${effect.id}`);
            }}
            renderResult={item => item.effects.map(effect => <ButtonLink key={effect.id} href={`${base}/journals/${effect.id}`}>مشاهدهٔ پیش‌نویس سند افتتاحیه</ButtonLink>)}
          />
          {allowZero && <Button variant="secondary" onClick={() => {
            form.clearErrors();
            setRequestKey(crypto.randomUUID());
          }}>شروع با مانده صفر</Button>}
        </div>}
      </div>
      {review.error ? <FormMessage>{errorMessage(review.error)}</FormMessage> : null}
      {result.limited && <FormMessage tone="warning">برای ساخت سند از مانده‌های فرم‌ها، دسترسی به همهٔ شعب، سرفصل‌ها و مبدأ مانده‌ها لازم است.</FormMessage>}
      {(result.rows.length > 0 || result.limited || Boolean(review.error)) && <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm">{count(sourceRows.length)} مانده از فرم‌ها
          {issues > 0 && <span className="ms-2 text-warning">{count(issues)} مورد نیازمند اصلاح</span>}
        </p>
        <Button variant="ghost" busy={review.loading} onClick={review.reload}>بازخوانی مانده‌ها</Button>
      </div>}
      {result.rows.length > 0 && <OpeningInputTable rows={result.rows} />}
    </Panel>
    {result.editable
      ? <JournalEditorView openingPeriod={period} embedded openingReview={result} openingReviewPending={pending} />
      : <FormMessage tone="warning">ورود مانده و تهیهٔ پیش‌نویس افتتاحیه برای این سال در دسترس نیست.</FormMessage>}
    {requestKey && <ConfirmDialog open title="تهیه پیش‌نویس افتتاحیهٔ بدون مانده"
      description={`تأیید می‌کنید که ماندهٔ همهٔ حساب‌ها در تمام شعب در ${formatDate(period.start_date)} صفر است؟ پیش‌نویس بدون ردیف مالی برای بازبینی باز می‌شود.`}
      confirmDisabled={!allowZero || !result.editable}
      confirmLabel="تأیید و تهیه پیش‌نویس" busy={form.busy} error={form.formError}
      onCancel={() => { if (!form.busy) setRequestKey(undefined); }} onConfirm={async () => {
        const saved = await form.submit(() => journalsApi.createInitialOpening(company.company_id, period.fiscal_year, {
          request_key: requestKey, branch_id: null, description: '', lines: [], zero_balance_confirmed: true,
        }));
        if (saved) router.push(`${base}/journals/${saved.id}`);
      }}/>}
  </>;
}

function OpeningInputTable({ rows }: { rows: OpeningReviewRow[] }) {
  return <Table caption="مانده‌های واردشده در فرم‌ها" statistics={{ metrics: [
    { label: 'تعداد مانده‌ها', kind: 'count', icon: ListBulletsIcon },
    { label: 'طرف‌های حساب', kind: 'distinct', icon: UsersIcon, by: 'party' },
    { label: 'جمع مطالبات', kind: 'sum', icon: ArrowDownLeftIcon, group: 'receivable_irr' },
    { label: 'جمع بدهی‌ها', kind: 'sum', icon: ArrowUpRightIcon, group: 'payable_irr' },
  ] }}>
    <THead><tr><TH>مبدأ</TH><TH>شعبه</TH><TH>نوع مانده</TH><TH>مبلغ (ریال)</TH><TH>حساب معین</TH><TH>مرجع</TH></tr></THead>
    <tbody>{rows.map(row => <TR key={`${row.record_id}:${row.field}`}
      statistics={{ groups: [row.field], amountIrr: row.amount_irr, ids: { party: row.record_id } }}>
      <TD>{row.name}<span className="block text-xs text-muted">{masterDataKind[row.kind].label} · <bdi>{row.code}</bdi></span></TD>
      <TD>{row.branch_name ?? 'شعبه مرکزی'}</TD>
      <TD>{fieldLabels[row.field]}</TD>
      <TD className="tabular-nums">{formatJournalAmount(row.amount_irr, 'IRR')}</TD>
      <TD>{row.issue ? <span className="text-warning">{issueLabels[row.issue]}</span> : row.account_title
        ? <><bdi>{row.account_code}</bdi> · {row.account_title}</> : '—'}</TD>
      <TD>{row.reference || '—'}</TD>
    </TR>)}</tbody>
  </Table>;
}
