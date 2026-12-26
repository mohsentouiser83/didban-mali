'use client';

import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { CalendarMarkIcon as CalendarDotsIcon } from '@solar-icons/react/line-duotone/calendar-mark';
import { LockIcon } from '@solar-icons/react/line-duotone/lock';
import { LockUnlockedIcon as LockOpenIcon } from '@solar-icons/react/line-duotone/lock-unlocked';
import { useState } from 'react';
import { LockKeyholeIcon as LockKeyIcon } from '@solar-icons/react/line-duotone/lock-keyhole';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog, DialogPresence } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { ViewTabs, SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { TabContent } from '@/components/ui/section-tabs';
import { FiscalCloseView, useFiscalCloseAccess } from './fiscal-close-view';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { errorMessage } from '@/lib/api/messages';
import { journalRangeApi, periodsApi, type JournalRangeLock } from '@/lib/api/periods';
import { formatDate, formatDateTime, toPersianDigits } from '@/lib/format';
import { journalDateToIso } from '@/lib/journal-format';

export function JournalRangeLocksView() {
  const { company: { company_id: id }, can, access } = useCompany();
  const { period, loading, error, reload } = useCompanyPeriod();
  const canCloseYear = useFiscalCloseAccess();
  const [selected, setSelected] = useState('year');
  const view = canCloseYear ? selected : 'ranges';
  const ranges = view === 'ranges';
  const rows = useResource(ranges ? `journal-ranges:${id}` : null, signal => journalRangeApi.list(id, signal));
  const years = useResource(ranges ? `journal-range-years:${id}` : null, signal => periodsApi.list(id, signal));
  const allowed = can('periods', 'approve') && access?.branch_scope === 'all';
  const [dialog, setDialog] = useState<'new' | JournalRangeLock | null>(null);
  return <>
    <PageHeader icon={<LockKeyIcon size={24}/>} title="بستن دوره مالی" actions={ranges && allowed &&
      <Button disabled={years.loading || !years.data?.periods.length} onClick={() => setDialog('new')}>بستن بازه</Button>}/>
    {canCloseYear && <ViewTabs label="بستن دوره مالی" value={view} onChange={setSelected} options={[
      { value: 'year', label: 'اختتامیه و بستن سال' },
      { value: 'ranges', label: 'بازه‌های اسناد' },
    ]}/>}
    <TabContent value={view}>
      {!ranges ? period ? <FiscalCloseView key={period.fiscal_year} year={period.fiscal_year} embedded />
        : loading ? <SkeletonRows/> : error ? <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>}/>
        : <EmptyState title="سال مالی را تعریف یا انتخاب کنید." action={<ButtonLink href={`/companies/${id}/settings/periods`}>دوره‌های مالی</ButtonLink>}/>
        : <div className="grid min-w-0 grid-cols-1 gap-4">
          {years.error ? <ErrorState message={errorMessage(years.error)} action={<Button onClick={years.reload}>تلاش مجدد</Button>}/> : null}
          <Panel className="min-w-0 space-y-3">
            <Table stickyFirstColumn caption="قفل بازه اسناد حسابداری"
        statistics={{ loading: rows.loading, error: rows.error, metrics: [
          { label: 'تعداد بازه‌ها', kind: 'count', icon: CalendarDotsIcon },
          { label: 'بسته', kind: 'count', icon: LockIcon, group: 'closed' },
          { label: 'بازگشایی‌شده', kind: 'count', icon: LockOpenIcon, group: 'reopened' },
          { label: 'سال‌های مالی', kind: 'distinct', icon: CalendarBlankIcon, by: 'year' },
        ] }} emptyContent={rows.loading ? <SkeletonRows/> : rows.error ? <ErrorState message={errorMessage(rows.error)} action={<Button onClick={rows.reload}>تلاش مجدد</Button>}/> : <EmptyState title="بازه‌ای بسته نشده است."/>}>
              <THead><tr><TH>سال مالی</TH><TH>بازه تاریخ</TH><TH>بازه شماره</TH><TH>علت و زمان بستن</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
              <tbody>{(!rows.loading && !rows.error ? rows.data : undefined)?.map(row => <TR key={row.id} statistics={{ groups: [row.reopened_at ? 'reopened' : 'closed'], ids: { year: String(row.fiscal_year) } }}>
                <TD>{toPersianDigits(String(row.fiscal_year))}</TD><TD>{row.start_date ? `${formatDate(row.start_date)} تا ${formatDate(row.end_date!)}` : '—'}</TD>
                <TD>{row.start_sequence !== null ? `${toPersianDigits(String(row.start_sequence))} تا ${toPersianDigits(String(row.end_sequence))}` : '—'}</TD>
                <TD>{row.reason}<p className="text-xs text-muted">{formatDateTime(row.created_at)}</p></TD>
                <TD value={row.reopened_at ? 'بازگشایی‌شده' : 'بسته'}><Badge tone={row.reopened_at ? 'neutral' : 'warning'}>{row.reopened_at ? 'بازگشایی‌شده' : 'بسته'}</Badge>{row.reopened_at && <p className="text-xs text-muted">{row.reopen_reason} · {formatDateTime(row.reopened_at)}</p>}</TD>
                <TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات قفل سال ${toPersianDigits(String(row.fiscal_year))}`} actions={[...(allowed && !row.reopened_at ? [{ id: 'reopen', label: "بازگشایی", onSelect: () => setDialog(row) }] : [])]}/></TD>
              </TR>)}</tbody>
            </Table>
          </Panel>
        </div>}
    </TabContent>
    <DialogPresence>{dialog && <RangeDialog key={dialog === 'new' ? 'new' : dialog.id} row={dialog === 'new' ? undefined : dialog} years={years.data?.periods.map(year => year.fiscal_year) ?? []} companyId={id} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); rows.reload(); }}/>}</DialogPresence>
  </>;
}

function RangeDialog({ row, years, companyId, onClose, onSaved }: { row?: JournalRangeLock; years: number[]; companyId: string; onClose: () => void; onSaved: () => void }) {
  const [year, setYear] = useState(String(years[0] ?? ''));
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [startSequence, setStartSequence] = useState('');
  const [endSequence, setEndSequence] = useState('');
  const [reason, setReason] = useState('');
  const { submit, reject, busy, fieldErrors, formError } = useFormSubmit('range-lock');
  function number(value: string) {
    const normalized = value.replace(/[۰-۹]/g, digit => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)));
    return /^\d{1,18}$/.test(normalized) && BigInt(normalized)>0n ? String(BigInt(normalized)) : null;
  }
  async function save() {
    if (!reason.trim()) return reject({ reason: 'علت را وارد کنید.' });
    if (row) {
      if (await submit(() => journalRangeApi.reopen(companyId, row.id, reason.trim()))) onSaved();
      return;
    }
    const from = journalDateToIso(startDate), to = journalDateToIso(endDate);
    const first = number(startSequence), last = number(endSequence);
    if (!year) return reject({ fiscal_year: 'سال مالی را انتخاب کنید.' });
    if ((startDate || endDate) && (!from || !to || from > to)) return reject({ start_date: 'بازه تاریخ معتبر وارد کنید.' });
    if ((startSequence || endSequence) && (!first || !last || BigInt(first) > BigInt(last))) return reject({ start_sequence: 'بازه شماره معتبر وارد کنید.' });
    if (!from && !first) return reject({ start_date: 'حداقل یک بازه تاریخ یا شماره وارد کنید.' });
    if (await submit(() => journalRangeApi.create(companyId, { fiscal_year: Number(year), start_date: from, end_date: to, start_sequence: first, end_sequence: last, reason: reason.trim() }))) onSaved();
  }
  return <Dialog open title={row ? 'بازگشایی بازه اسناد' : 'بستن بازه اسناد'} onClose={() => { if (!busy) onClose(); }} footer={<Button busy={busy} onClick={() => void save()}>{row ? 'تأیید بازگشایی' : 'تأیید بستن بازه'}</Button>}>
    <div className="grid gap-3">
      {!row && <>
        <SelectField id="range-lock-fiscal_year" label="سال مالی" required value={year} options={years.map(value => ({ value: String(value), label: toPersianDigits(String(value)) }))} onChange={event => setYear(event.target.value)} error={fieldErrors.fiscal_year}/>
        <div className="grid gap-3 sm:grid-cols-2"><TextField id="range-lock-start_date" label="از تاریخ" calendar value={startDate} onChange={event => setStartDate(event.target.value)} error={fieldErrors.start_date}/><TextField id="range-lock-end_date" label="تا تاریخ" calendar value={endDate} onChange={event => setEndDate(event.target.value)} error={fieldErrors.end_date}/></div>
        <div className="grid gap-3 sm:grid-cols-2"><TextField id="range-lock-start_sequence" label="از شماره سند" ltr value={startSequence} onChange={event => setStartSequence(event.target.value)} error={fieldErrors.start_sequence}/><TextField id="range-lock-end_sequence" label="تا شماره سند" ltr value={endSequence} onChange={event => setEndSequence(event.target.value)} error={fieldErrors.end_sequence}/></div>
        <p className="text-sm text-warning">ثبت قطعی سند با تاریخ یا شماره در بازه بسته مسدود می‌شود.</p>
      </>}
      <TextField id="range-lock-reason" label="علت" required value={reason} onChange={event => setReason(event.target.value)} error={fieldErrors.reason}/>
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
