'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';

import { JournalEditorView } from '@/components/ledger/journal-editor-view';
import { Button, ButtonLink } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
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
import { accountRoleSettingsPath } from '@/lib/settings-catalog';
import { formatDate } from '@/lib/format';

const fieldLabels = { balance_irr: 'موجودی', receivable_irr: 'طلب ما', payable_irr: 'بدهی ما' };
const issueLabels = {
  inactive: 'رکورد غیرفعال است',
  currency: 'ماندهٔ ارزی به ثبت حسابداری نیاز دارد',
  mapping: 'حساب معین یا تفصیلی مرتبط تنظیم نشده است',
};

export function OpeningBalancesView() {
  const { can } = useCompany();
  const { period, loading, error, reload } = useCompanyPeriod();
  const { company } = useCompany();
  if (loading) return <Panel><SkeletonRows rows={5} /></Panel>;
  if (period) return <PeriodOpening key={period.fiscal_year} period={period} />;
  return <Panel>{error ? <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} /> :
    <EmptyState title={can('periods', 'view') ? 'سال مالی شروع کار را تعریف یا انتخاب کنید.' : 'برای انتخاب سال مالی به مجوز مشاهدهٔ دوره‌ها نیاز دارید.'}
      action={can('periods', 'view') ? <ButtonLink href={`/companies/${company.company_id}/settings/periods`}>دوره‌های مالی</ButtonLink> : undefined} />}
  </Panel>;
}

function PeriodOpening({ period }: { period: FiscalPeriod }) {
  const { company, can, access } = useCompany();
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
  const hasAmounts = result.rows.some(row => row.amount_irr !== '0');
  const pending = review.loading || Boolean(review.error);
  const allowZero = access?.branch_scope === 'all' && !hasAmounts && !result.limited && !pending;

  return <>
    <Panel className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PanelTitle>مانده‌های شروع کار · {formatDate(period.start_date)}</PanelTitle>
        <Button variant="secondary" onClick={review.reload} busy={review.loading}>بارگیری دوبارهٔ مانده‌ها</Button>
      </div>
      {review.error ? <FormMessage>{errorMessage(review.error)}</FormMessage> : null}
      {result.limited ? <FormMessage tone="warning">برای ساخت سند از مانده‌های فرم‌ها، دسترسی به همهٔ شعب، سرفصل‌ها و مبدأ مانده‌ها لازم است.</FormMessage> : null}
      {result.rows.length ? <OpeningInputTable rows={result.rows} /> :
        <EmptyState title="مانده‌ای از فرم‌ها دریافت نشده است."
          description="ماندهٔ هر بانک، صندوق یا طرف حساب را در فرم همان رکورد وارد کنید." />}
      {result.rows.some(row => row.issue === 'mapping') && can('chart_of_accounts', 'view') ? (
        <ButtonLink className="justify-self-start" variant="secondary" href={accountRoleSettingsPath(company.company_id)}>حساب‌های پیش‌فرض عملیات</ButtonLink>
      ) : null}
    </Panel>
    {result.editable ? <>
      {allowZero && <div className="flex justify-end">
        <Button variant="secondary" onClick={() => { form.clearErrors(); setRequestKey(crypto.randomUUID()); }}>تهیه افتتاحیهٔ بدون مانده</Button>
      </div>}
      <JournalEditorView openingPeriod={period} embedded openingReview={result} openingReviewPending={pending} />
    </> : <FormMessage tone="warning">ورود مانده و تهیهٔ پیش‌نویس افتتاحیه برای این سال در دسترس نیست.</FormMessage>}
    {requestKey && <ConfirmDialog open title="تهیه پیش‌نویس افتتاحیهٔ بدون مانده"
      description="تأیید می‌کنید که ماندهٔ افتتاحیهٔ این سال صفر است؟ پیش‌نویس برای بازبینی باز می‌شود."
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
  return <Table caption="مانده‌های واردشده در فرم‌ها">
    <THead><tr><TH>مبدأ</TH><TH>شعبه</TH><TH>نوع مانده</TH><TH>مبلغ (ریال)</TH><TH>حساب معین</TH><TH>مرجع</TH></tr></THead>
    <tbody>{rows.map(row => <TR key={`${row.record_id}:${row.field}`}>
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
