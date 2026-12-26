'use client';

import { ArrowRightIcon } from '@solar-icons/react/linear/arrow-right';
import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { HistoryIcon as ClockCounterClockwiseIcon } from '@solar-icons/react/line-duotone/history';
import { LockKeyholeIcon as LockKeyIcon } from '@solar-icons/react/line-duotone/lock-keyhole';
import { LockKeyholeUnlockedIcon as LockKeyOpenIcon } from '@solar-icons/react/line-duotone/lock-keyhole-unlocked';
import { ClipboardPenIcon as NotePencilIcon } from '@solar-icons/react/line-duotone/clipboard-pen';
import { useEffect, useRef, useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField } from '@/components/ui/field';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { isApiError } from '@/lib/api/client';
import { errorMessage } from '@/lib/api/messages';
import { periodsApi, type FiscalMonth, type FiscalPeriod, type PeriodEvent } from '@/lib/api/periods';
import { formatDate, formatDateTime, formatMonthName, toPersianDigits } from '@/lib/format';

// D30: the twelve monthly posting locks of one fiscal year. One dialog holds the
// month list and its lock and history views, so focus never moves between stacked overlays.

type View =
  | { kind: 'list' }
  | { kind: 'lock'; month: number; isClosed: boolean }
  | { kind: 'history'; month: number };

const VIEW_HEADING_ID = 'fiscal-months-view-heading';

function digits(value: number) {
  return toPersianDigits(String(value));
}

function monthActionsLabel(month: FiscalMonth, year: number) {
  return `عملیات ${formatMonthName(month.start_date)} ${digits(year)}`;
}

function monthStatus(month: FiscalMonth) {
  return <Badge tone={month.is_closed ? 'neutral' : 'success'}>{month.is_closed ? 'بسته' : 'باز'}</Badge>;
}

export function PeriodEventList({ events, labels }: {
  events: PeriodEvent[];
  labels: Record<PeriodEvent['action'], string>;
}) {
  return (
    <ol className="divide-y divide-border">
      {events.map((event) => (
        <li key={event.version} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0">
          <p className="text-sm font-medium">{labels[event.action]}</p>
          <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted">
            {event.actor_name ? <span>{event.actor_name}</span> : null}
            <time dateTime={event.created_at}>{formatDateTime(event.created_at)}</time>
            <span>نسخهٔ {digits(event.version)}</span>
          </div>
          {event.reason ? <p className="wrap-anywhere whitespace-pre-wrap text-sm">{event.reason}</p> : null}
        </li>
      ))}
    </ol>
  );
}

export function FiscalMonthsDialog({ companyId, period, onClose }: {
  companyId: string;
  period: FiscalPeriod;
  onClose: () => void;
}) {
  const { can } = useCompany();
  const year = period.fiscal_year;
  const months = useResource(`period-months:${companyId}:${year}`, (signal) =>
    periodsApi.months(companyId, year, signal),
  );
  const [view, setView] = useState<View>({ kind: 'list' });
  const [locking, setLocking] = useState(false);
  const [returnMonth, setReturnMonth] = useState<number | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const active = view.kind === 'list' ? undefined : months.data?.find((row) => row.month === view.month);
  const activeName = active ? formatMonthName(active.start_date) : '';

  const title = view.kind === 'lock' && active
    ? `${view.isClosed ? 'بستن' : 'بازگشایی'} ${activeName} ${digits(year)}`
    : view.kind === 'history' && active
      ? `تاریخچهٔ ${activeName} ${digits(year)}`
      : `ماه‌های دورهٔ ${digits(year)}`;

  function backToList(month: number) {
    setReturnMonth(month);
    setView({ kind: 'list' });
  }

  function saveMonth(saved: FiscalMonth) {
    if (months.data) months.setData(months.data.map((row) => (row.month === saved.month ? saved : row)));
    backToList(saved.month);
  }

  // The row trigger that opened a lock or history view unmounts with the list.
  // Once the list renders again, return focus to that row's trigger, or to the list.
  useEffect(() => {
    if (view.kind !== 'list' || returnMonth === null || !months.data) return;
    const list = listRef.current;
    if (!list) return;
    const row = months.data.find((item) => item.month === returnMonth);
    const label = row ? monthActionsLabel(row, year) : null;
    const trigger = label
      ? Array.from(list.querySelectorAll<HTMLButtonElement>('button[aria-haspopup="menu"]')).find(
        (button) => button.getAttribute('aria-label') === label,
      )
      : undefined;
    (trigger ?? list).focus();
    setReturnMonth(null);
  }, [view.kind, returnMonth, months.data, year]);

  function actionsFor(month: FiscalMonth): RowAction[] {
    const actions: RowAction[] = [{
      id: 'history',
      label: 'تاریخچهٔ ماه',
      icon: <ClockCounterClockwiseIcon size={16} />,
      onSelect: () => setView({ kind: 'history', month: month.month }),
    }];
    if (can('periods', 'approve')) {
      actions.push({
        id: 'lock',
        label: month.is_closed ? 'بازگشایی ماه' : 'بستن ماه',
        icon: month.is_closed ? <LockKeyOpenIcon size={16} /> : <LockKeyIcon size={16} />,
        onSelect: () => setView({ kind: 'lock', month: month.month, isClosed: !month.is_closed }),
      });
    }
    return actions;
  }

  return (
    <Dialog
      open
      size="lg"
      onClose={locking ? () => undefined : onClose}
      title={title}
      icon={<CalendarBlankIcon size={22} />}
    >
      {view.kind === 'lock' && active ? (
        <MonthLockForm
          key={`${active.month}:${view.isClosed}`}
          companyId={companyId}
          month={active}
          isClosed={view.isClosed}
          yearClosed={period.is_closed}
          loading={months.loading}
          reloadFailed={months.error !== undefined}
          onConflict={months.reload}
          onBusyChange={setLocking}
          onBack={() => backToList(active.month)}
          onSaved={saveMonth}
        />
      ) : view.kind === 'history' && active ? (
        <MonthHistory
          companyId={companyId}
          month={active}
          onBack={() => backToList(active.month)}
        />
      ) : months.loading && !months.data ? (
        <SkeletonRows rows={6} />
      ) : !months.data ? (
        <ErrorState message={errorMessage(months.error)} />
      ) : (
        <div ref={listRef} tabIndex={-1} className="flex flex-col gap-3 focus-visible:outline-none" aria-busy={months.loading}>
          <p className="text-sm text-muted">
            هر ماه جداگانه بسته و بازگشایی می‌شود. سال مالی فقط وقتی همهٔ ماه‌هایش بسته باشند بسته می‌شود.
          </p>
          <Table stickyFirstColumn caption={`نام، تاریخ آغاز، تاریخ پایان و وضعیت ماه‌های دورهٔ ${digits(year)}`}>
            <THead>
              <tr>
                <TH>ماه</TH>
                <TH>وضعیت</TH>
                <TH>آغاز</TH>
                <TH>پایان</TH>
                <TH className="w-px"><span className="sr-only">عملیات</span></TH>
              </tr>
            </THead>
            <tbody>
              {months.data.map((month) => (
                <TR key={month.month}>
                  <TD className="font-medium">{formatMonthName(month.start_date)}</TD>
                  <TD>{monthStatus(month)}</TD>
                  <TD className="whitespace-nowrap">{formatDate(month.start_date)}</TD>
                  <TD className="whitespace-nowrap">{formatDate(month.end_date)}</TD>
                  <TD className="text-end w-px whitespace-nowrap">
                    <RowActions
                      label={monthActionsLabel(month, year)}
                      actions={actionsFor(month)}
                    />
                  </TD>
                </TR>
              ))}
            </tbody>
          </Table>
        </div>
      )}
    </Dialog>
  );
}

// Moves focus to the heading of a view the user switched to inside the open dialog.
function ViewHeading({ children, onBack }: { children: string; onBack: () => void }) {
  useEffect(() => {
    document.getElementById(VIEW_HEADING_ID)?.focus();
  }, []);
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 id={VIEW_HEADING_ID} tabIndex={-1} className="text-sm font-medium focus-visible:outline-none">
        {children}
      </h3>
      <Button variant="secondary" icon={<ArrowRightIcon size={16} aria-hidden />} onClick={onBack}>
        بازگشت به ماه‌ها
      </Button>
    </div>
  );
}

function MonthLockForm({
  companyId, month, isClosed, yearClosed, loading, reloadFailed, onConflict, onBusyChange, onBack, onSaved,
}: {
  companyId: string;
  month: FiscalMonth;
  isClosed: boolean;
  yearClosed: boolean;
  loading: boolean;
  reloadFailed: boolean;
  onConflict: () => void;
  onBusyChange: (busy: boolean) => void;
  onBack: () => void;
  onSaved: (month: FiscalMonth) => void;
}) {
  const [reason, setReason] = useState('');
  const { busy, fieldErrors, formError, reject, submit } = useFormSubmit('month-lock');
  const toast = useToast();
  const name = formatMonthName(month.start_date);
  const alreadyChanged = month.is_closed === isClosed;
  const blockedByYear = !isClosed && yearClosed;
  const unavailable = loading || alreadyChanged || reloadFailed || blockedByYear;

  useEffect(() => {
    onBusyChange(busy);
    return () => onBusyChange(false);
  }, [busy, onBusyChange]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (unavailable) return;
    if (!reason.trim()) return reject({ reason: 'دلیل تغییر وضعیت ماه را وارد کنید.' });
    const saved = await submit(async () => {
      try {
        return await periodsApi.changeMonthLock(companyId, month, isClosed, reason.trim());
      } catch (error) {
        if (isApiError(error) && error.status === 409) onConflict();
        throw error;
      }
    });
    if (!saved) return;
    toast.success(isClosed ? `${name} بسته شد.` : `${name} بازگشایی شد.`);
    onSaved(saved);
  }

  return (
    <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
      <ViewHeading onBack={onBack}>{`${formatDate(month.start_date)} تا ${formatDate(month.end_date)}`}</ViewHeading>
      <p className="text-sm text-muted">
        {isClosed
          ? 'با بستن این ماه، ثبت قطعی سند با تاریخ این ماه مسدود می‌شود. تهیه و ویرایش پیش‌نویس ادامه دارد.'
          : 'این ماه دوباره برای ثبت قطعی سند در دسترس قرار می‌گیرد.'}
      </p>
      <div className="flex flex-wrap items-center gap-2 text-sm" aria-live="polite">
        {monthStatus(month)}
        <span className="text-muted">نسخهٔ {digits(month.version)}</span>
      </div>
      <TextAreaField
        id="month-lock-reason"
        label="دلیل"
        icon={<NotePencilIcon size={18} />}
        required
        maxLength={500}
        value={reason}
        onChange={(event) => setReason(event.target.value)}
        error={fieldErrors.reason}
      />
      <FormMessage>
        {blockedByYear
          ? 'برای بازگشایی این ماه، ابتدا سال مالی را بازگشایی کنید.'
          : reloadFailed ? 'دریافت وضعیت تازهٔ ماه انجام نشد.' : formError}
      </FormMessage>
      <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
        <Button variant="cancel" onClick={onBack} disabled={busy}>انصراف</Button>
        <Button
          type="submit"
          variant={isClosed ? 'destructive' : 'primary'}
          disabled={unavailable}
          busy={busy}
          busyLabel="در حال ذخیره"
        >
          {isClosed ? 'بستن ماه' : 'بازگشایی ماه'}
        </Button>
      </div>
    </form>
  );
}

const monthEventLabels = { created: 'تعریف ماه', closed: 'بستن ماه', reopened: 'بازگشایی ماه' };

function MonthHistory({ companyId, month, onBack }: {
  companyId: string;
  month: FiscalMonth;
  onBack: () => void;
}) {
  const history = useResource(`month-history:${companyId}:${month.fiscal_year}:${month.month}`, (signal) =>
    periodsApi.monthHistory(companyId, month.fiscal_year, month.month, signal),
  );

  return (
    <div className="flex flex-col gap-4">
      <ViewHeading onBack={onBack}>{`${formatDate(month.start_date)} تا ${formatDate(month.end_date)}`}</ViewHeading>
      {history.loading ? <SkeletonRows rows={3} /> : !history.data ? (
        <ErrorState message={errorMessage(history.error)} />
      ) : (
        <PeriodEventList events={history.data} labels={monthEventLabels} />
      )}
    </div>
  );
}
