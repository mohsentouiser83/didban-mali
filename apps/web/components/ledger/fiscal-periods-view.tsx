'use client';

import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { HistoryIcon as ClockCounterClockwiseIcon } from '@solar-icons/react/line-duotone/history';
import { LockKeyholeIcon as LockKeyIcon } from '@solar-icons/react/line-duotone/lock-keyhole';
import { LockKeyholeUnlockedIcon as LockKeyOpenIcon } from '@solar-icons/react/line-duotone/lock-keyhole-unlocked';
import { ClipboardPenIcon as NotePencilIcon } from '@solar-icons/react/line-duotone/clipboard-pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { useState, type FormEvent } from 'react';

import { FiscalMonthsDialog, PeriodEventList } from '@/components/ledger/fiscal-months-dialog';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { isApiError } from '@/lib/api/client';
import { errorMessage } from '@/lib/api/messages';
import { periodsApi, type FiscalPeriod } from '@/lib/api/periods';
import { formatDate, toPersianDigits } from '@/lib/format';

type DialogSelection =
  | { kind: 'create' }
  | { kind: 'history'; year: number }
  | { kind: 'months'; year: number }
  | { kind: 'lock'; year: number; isClosed: boolean };

function yearLabel(year: number) {
  return toPersianDigits(String(year));
}

function periodStatus(period: FiscalPeriod) {
  return <Badge tone={period.is_closed ? 'neutral' : 'success'}>{period.is_closed ? 'بسته' : 'باز'}</Badge>;
}

export function FiscalPeriodsView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const resource = useCompanyPeriod();
  const [dialog, setDialog] = useState<DialogSelection | null>(null);
  const data = resource.data;
  const activePeriod = dialog?.kind === 'lock' || dialog?.kind === 'months'
    ? data?.periods.find((period) => period.fiscal_year === dialog.year)
    : undefined;

  function savePeriod(saved: FiscalPeriod) {
    if (data) {
      const periods = data.periods.filter((period) => period.fiscal_year !== saved.fiscal_year);
      periods.push(saved);
      periods.sort((a, b) => b.fiscal_year - a.fiscal_year);
      resource.setData({ ...data, periods });
    }
    setDialog(null);
  }

  const canViewClose = can('reports', 'view') && can('reconciliation', 'view') && can('journals', 'view') && can('payroll', 'view');

  function actionsFor(period: FiscalPeriod): RowAction[] {
    const actions: RowAction[] = [{
      id: 'months',
      label: 'ماه‌های دوره',
      icon: <CalendarBlankIcon size={16} />,
      onSelect: () => setDialog({ kind: 'months', year: period.fiscal_year }),
    }, {
      id: 'history',
      label: 'تاریخچهٔ دوره',
      icon: <ClockCounterClockwiseIcon size={16} />,
      onSelect: () => setDialog({ kind: 'history', year: period.fiscal_year }),
    }];
    if (can('periods', 'approve')) {
      actions.push({
        id: 'lock',
        label: period.is_closed ? 'بازگشایی دوره' : 'بستن دوره',
        icon: period.is_closed ? <LockKeyOpenIcon size={16} /> : <LockKeyIcon size={16} />,
        onSelect: () => setDialog({
          kind: 'lock', year: period.fiscal_year, isClosed: !period.is_closed,
        }),
      });
    }
    return actions;
  }

  return (
    <>
      <PageHeader
        icon={<CalendarBlankIcon size={24} />}
        title="دوره‌های مالی"
        actions={can('periods', 'create') && data ? (
          <Button icon={<PlusIcon size={18} aria-hidden />} onClick={() => setDialog({ kind: 'create' })}>
            دورهٔ جدید
          </Button>
        ) : null}
      />
      <TableToolbarScope><Panel aria-label="دوره‌های مالی شرکت" aria-busy={resource.loading} className="flex flex-col gap-4">
        {can('periods', 'export') ? (
          <TableExchange><WorkbookExportLink companyId={companyId} kind="periods" /></TableExchange>
        ) : null}
        {!data && resource.loading ? (
          <SkeletonRows />
        ) : !data ? (
          <ErrorState message={errorMessage(resource.error)} />
        ) : <Table stickyFirstColumn caption="سال، تاریخ آغاز، تاریخ پایان و وضعیت هر دورهٔ مالی" emptyContent={<EmptyState
            icon={<CalendarBlankIcon size={40} />}
            title="هنوز دوره‌ای تعریف نشده است"
          />}>
            <THead>
              <tr>
                <TH>سال مالی</TH>
                <TH>وضعیت</TH>
                <TH>آغاز دوره</TH>
                <TH>پایان دوره</TH>
                <TH className="w-px"><span className="sr-only">عملیات</span></TH>
              </tr>
            </THead>
            <tbody>
              {!(data.periods.length === 0) ? data.periods.map((period) => {
                const href = canViewClose ? `/companies/${companyId}/settings/periods/${period.fiscal_year}` : undefined;
                return <TR key={period.fiscal_year} detail={href}>
                  <TD className="font-medium tabular-nums">
                    {href ? <TableDataLink href={href}>{yearLabel(period.fiscal_year)} · پایان دوره</TableDataLink> : yearLabel(period.fiscal_year)}
                    {period.fiscal_year === data.current_fiscal_year ? (
                      <span className="ms-2 text-xs text-muted">جاری</span>
                    ) : null}
                  </TD>
                  <TD>{periodStatus(period)}</TD>
                  <TD className="whitespace-nowrap">{formatDate(period.start_date)}</TD>
                  <TD className="whitespace-nowrap">{formatDate(period.end_date)}</TD>
                  <TD className="text-end w-px whitespace-nowrap">
                    <RowActions label={`عملیات دورهٔ ${yearLabel(period.fiscal_year)}`} actions={actionsFor(period)} />
                  </TD>
                </TR>;
              }) : null}
            </tbody>
          </Table>}
      </Panel></TableToolbarScope>
      <DialogPresence>{dialog?.kind === 'create' && data ? (
        <CreatePeriodDialog
          companyId={companyId}
          currentYear={data.current_fiscal_year}
          onClose={() => setDialog(null)}
          onSaved={savePeriod}
        />
      ) : null}</DialogPresence>
      <DialogPresence>{dialog?.kind === 'lock' && activePeriod ? (
        <PeriodLockDialog
          companyId={companyId}
          period={activePeriod}
          isClosed={dialog.isClosed}
          loading={resource.loading}
          reloadFailed={resource.error !== undefined}
          onConflict={resource.reload}
          onClose={() => setDialog(null)}
          onSaved={savePeriod}
        />
      ) : null}</DialogPresence>
      <DialogPresence>{dialog?.kind === 'months' && activePeriod ? (
        <FiscalMonthsDialog companyId={companyId} period={activePeriod} onClose={() => setDialog(null)} />
      ) : null}</DialogPresence>
      <DialogPresence>{dialog?.kind === 'history' ? (
        <PeriodHistoryDialog companyId={companyId} year={dialog.year} onClose={() => setDialog(null)} />
      ) : null}</DialogPresence>
    </>
  );
}

export function CreatePeriodDialog({ companyId, currentYear, onClose, onSaved }: {
  companyId: string;
  currentYear: number;
  onClose: () => void;
  onSaved: (period: FiscalPeriod) => void;
}) {
  const [year, setYear] = useState(yearLabel(currentYear));
  const { busy, fieldErrors, formError, reject, submit } = useFormSubmit('create-period');
  const toast = useToast();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const digits = year.trim()
      .replace(/[۰-۹]/g, (digit) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
      .replace(/[٠-٩]/g, (digit) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)));
    if (!/^[0-9]{4}$/.test(digits)) return reject({ fiscal_year: 'سال مالی را با چهار رقم وارد کنید.' });
    const saved = await submit(() => periodsApi.create(companyId, Number(digits)));
    if (!saved) return;
    toast.success(`دورهٔ مالی ${yearLabel(saved.fiscal_year)} ساخته شد.`);
    onSaved(saved);
  }

  return (
    <Dialog
      open
      onClose={busy ? () => undefined : onClose}
      title="دورهٔ مالی جدید"
      icon={<CalendarBlankIcon size={22} />}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <TextField
          id="create-period-fiscal_year"
          label="سال مالی"
          required
          icon={<CalendarBlankIcon size={18} />}
          hint="سال شمسیِ پایان دوره را وارد کنید."
          inputMode="numeric"
          ltr
          data-initial-focus
          value={year}
          onChange={(event) => setYear(event.target.value)}
          error={fieldErrors.fiscal_year}
        />
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="cancel" onClick={onClose} disabled={busy}>انصراف</Button>
          <Button type="submit" busy={busy} busyLabel="در حال ساخت">ساخت دوره</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function PeriodLockDialog({
  companyId, period, isClosed, loading, reloadFailed, onConflict, onClose, onSaved,
}: {
  companyId: string;
  period: FiscalPeriod;
  isClosed: boolean;
  loading: boolean;
  reloadFailed: boolean;
  onConflict: () => void;
  onClose: () => void;
  onSaved: (period: FiscalPeriod) => void;
}) {
  const [reason, setReason] = useState('');
  const { busy, fieldErrors, formError, reject, submit } = useFormSubmit('period-lock');
  const toast = useToast();
  const action = isClosed ? 'بستن دوره' : 'بازگشایی دوره';
  const alreadyChanged = period.is_closed === isClosed;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (alreadyChanged || reloadFailed || loading) return;
    if (!reason.trim()) return reject({ reason: 'دلیل تغییر وضعیت دوره را وارد کنید.' });
    const saved = await submit(async () => {
      try {
        return await periodsApi.changeLock(companyId, period, isClosed, reason.trim());
      } catch (error) {
        if (isApiError(error) && error.status === 409) onConflict();
        throw error;
      }
    });
    if (!saved) return;
    toast.success(isClosed ? 'دورهٔ مالی بسته شد.' : 'دورهٔ مالی بازگشایی شد.');
    onSaved(saved);
  }

  return (
    <Dialog
      open
      onClose={busy ? () => undefined : onClose}
      title={`${action}ٔ ${yearLabel(period.fiscal_year)}`}
      description={isClosed
        ? 'پیش از بستن سال، همهٔ ماه‌های آن باید بسته باشند. '
          + 'با بستن این دوره، ثبت قطعی سند با تاریخ این سال مالی مسدود می‌شود.'
        : 'قفل سال باز می‌شود. برای ثبت سند در ماه بسته، بازگشایی همان ماه نیز الزامی است.'}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2 text-sm" aria-live="polite">
          {periodStatus(period)}
          <span className="text-muted">نسخهٔ {yearLabel(period.version)}</span>
        </div>
        <TextAreaField
          id="period-lock-reason"
          label="دلیل"
          icon={<NotePencilIcon size={18} />}
          required
          maxLength={500}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          error={fieldErrors.reason}
        />
        <FormMessage>{reloadFailed ? 'دریافت وضعیت تازهٔ دوره انجام نشد.' : formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="cancel" onClick={onClose} disabled={busy} data-initial-focus>انصراف</Button>
          <Button
            type="submit"
            variant={isClosed ? 'destructive' : 'primary'}
            disabled={loading || alreadyChanged || reloadFailed}
            busy={busy}
            busyLabel="در حال ذخیره"
          >
            {action}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

const eventLabels = { created: 'تعریف دوره', closed: 'بستن دوره', reopened: 'بازگشایی دوره' };

function PeriodHistoryDialog({ companyId, year, onClose }: {
  companyId: string;
  year: number;
  onClose: () => void;
}) {
  const { can } = useCompany();
  const history = useResource(`period-history:${companyId}:${year}`, (signal) =>
    periodsApi.history(companyId, year, signal),
  );

  return (
    <Dialog
      open
      onClose={onClose}
      title={`تاریخچهٔ دورهٔ ${yearLabel(year)}`}
      icon={<ClockCounterClockwiseIcon size={22} />}
    >
      {can('periods', 'export') ? (
        <div className="mb-4 flex flex-wrap gap-2">
          <WorkbookExportLink companyId={companyId} kind="period-history" filters={{ fiscal_year: year }} />
        </div>
      ) : null}
      {history.loading ? <SkeletonRows rows={3} /> : !history.data ? (
        <ErrorState message={errorMessage(history.error)} />
      ) : (
        <PeriodEventList events={history.data} labels={eventLabels} />
      )}
    </Dialog>
  );
}
