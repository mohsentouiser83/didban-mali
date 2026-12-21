'use client';

import { CalendarBlankIcon } from '@phosphor-icons/react/dist/csr/CalendarBlank';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { TextField } from '@/components/ui/field';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatDate } from '@/lib/format';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useCompanyPeriod } from './company-period-provider';

type DateParameter = 'as_of' | 'through' | 'day';
type DateRange = { start_date: string; end_date: string };

function validIso(value: string | null) {
  return value && journalDateToIso(journalDateInput(value)) === value ? value : null;
}

function reportDateParameter(path: string, view: string | null): DateParameter | undefined {
  if (/\/(sales|purchases)\/open-items$|\/treasury\/liquidity(\/forecast)?$/.test(path)) return 'as_of';
  const analysis = path.match(/\/reports\/financial-review(?:\/([^/]+))?$/);
  if (analysis && !['margin', 'margin-variance', 'profitability', 'replenishment', 'discount'].includes(analysis[1] ?? view ?? '')) return 'as_of';
  if (/\/reconciliation\/(inventory|receipt|payment|bank-status)$|\/fixed-assets\/reconciliation$|\/reconciliation\/vat-reconciliation$|\/treasury\/liquidity\/forecast\/snapshots\/[^/]+$|\/treasury\/channels\/[0-9a-f-]{36}$/.test(path)) return 'through';
  if (path.endsWith('/settings/model-usage')) return 'day';
}

export function useReportDate(parameter: DateParameter) {
  const params = useSearchParams();
  const linked = params.get(parameter);
  const { period } = useCompanyPeriod();
  const today = parameter === 'day' ? new Date().toISOString().slice(0, 10) : journalDateToIso(journalDateInput())!;
  const fallback = parameter !== 'day' && period && period.end_date < today ? period.end_date : today;
  return validIso(linked) ?? fallback;
}

export function WorkspaceReportDate() {
  const path = usePathname();
  const params = useSearchParams();
  if (/\/companies\/[^/]+\/reports(?:\/standard\/[^/]+)?$|\/treasury\/activity$|\/payroll\/[0-9a-f-]{36}$/.test(path)) return <ReportRangeControl key={path} />;
  const parameter = reportDateParameter(path, params.get('view'));
  return parameter ? <ReportDateControl key={path + parameter} parameter={parameter} /> : null;
}

function ReportDateControl({ parameter }: { parameter: DateParameter }) {
  const date = useReportDate(parameter);
  const path = usePathname();
  const params = useSearchParams();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState('');
  const { fieldErrors, reject, clearErrors } = useFormSubmit('workspace-report');
  const title = parameter === 'day' ? 'روز مبنا (UTC)' : parameter === 'through' ? 'تا تاریخ' : 'تاریخ مبنا';

  function apply(value: string | null) {
    const next = new URLSearchParams(params.toString());
    if (value) next.set(parameter, value);
    else next.delete(parameter);
    router.replace(next.size ? `${path}?${next}` : path, { scroll: false });
    setOpen(false);
  }

  return <>
    <Button variant="secondary" className="shrink-0 px-2 whitespace-nowrap" icon={<CalendarBlankIcon size={18}/>}
      aria-label={`${title}، ${formatDate(date)}`} aria-haspopup="dialog"
      onClick={() => { setInput(journalDateInput(date)); clearErrors(); setOpen(true); }}>
      {formatDate(date)}
    </Button>
    <Dialog open={open} title={title} onClose={() => setOpen(false)} footer={<Button variant="secondary" onClick={() => apply(null)}>تاریخ پیش‌فرض</Button>}>
      <form className="grid gap-3" onSubmit={event => {
        event.preventDefault();
        const iso = journalDateToIso(input);
        if (!iso || /\/reports\/financial-review(?:\/[^/]+)?$/.test(path) && iso > journalDateToIso(journalDateInput())!) {
          reject({ date: 'تاریخ معتبر وارد کنید.' });
          return;
        }
        apply(iso);
      }}>
        <TextField id="workspace-report-date" label={title} calendar ltr required value={input} error={fieldErrors.date} onChange={event => { setInput(event.target.value); clearErrors(); }}/>
        <Button type="submit">اعمال</Button>
      </form>
    </Dialog>
  </>;
}

export function useReportRange() {
  const params = useSearchParams();
  const path = usePathname();
  const { period } = useCompanyPeriod();
  const start = validIso(params.get('start_date'));
  const end = validIso(params.get('end_date'));
  const today = journalDateToIso(journalDateInput())!;
  const explicit = start && end && start <= end ? { start_date: start, end_date: end } : undefined;
  const attendance = /\/payroll\/[0-9a-f-]{36}$/.test(path);
  const treasury = path.endsWith('/treasury/activity');
  const defaultRange = attendance ? {
    start_date: journalDateToIso(journalDateInput().replace(/[۰-۹]{2}$/, '۰۱'))!,
    end_date: today,
  } : period ? {
    start_date: period.start_date,
    end_date: treasury && today >= period.start_date && today <= period.end_date ? today : period.end_date,
  } : treasury ? { start_date: today, end_date: today } : undefined;
  return { explicit, range: explicit ?? defaultRange };
}

function ReportRangeControl() {
  const { range } = useReportRange();
  const path = usePathname();
  const params = useSearchParams();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const { fieldErrors, reject, clearErrors } = useFormSubmit('workspace-range');
  function apply(value?: DateRange) {
    const next = new URLSearchParams(params.toString());
    next.delete('start_date');
    next.delete('end_date');
    if (value) {
      next.set('start_date', value.start_date);
      next.set('end_date', value.end_date);
    }
    router.replace(next.size ? `${path}?${next}` : path, { scroll: false });
    setOpen(false);
  }
  return <>
    <Button variant="secondary" className="shrink-0 px-2 whitespace-nowrap" icon={<CalendarBlankIcon size={18}/>}
      aria-label={range ? `بازه گزارش، ${formatDate(range.start_date)} تا ${formatDate(range.end_date)}` : 'بازه گزارش'} aria-haspopup="dialog"
      onClick={() => { setStart(range ? journalDateInput(range.start_date) : ''); setEnd(range ? journalDateInput(range.end_date) : ''); clearErrors(); setOpen(true); }}>
      بازه گزارش
    </Button>
    <Dialog open={open} title="بازه گزارش" onClose={() => setOpen(false)} footer={<Button variant="secondary" onClick={() => apply()}>بازه پیش‌فرض</Button>}>
      <form className="grid gap-3" noValidate onSubmit={event => {
        event.preventDefault();
        const from = journalDateToIso(start);
        const to = journalDateToIso(end);
        if (!from || !to || to < from) {
          const errors: Record<string, string> = {};
          if (!from) errors.start = 'تاریخ شروع معتبر وارد کنید.';
          if (!to || !!from && to < from) errors.end = 'تاریخ پایان معتبر وارد کنید.';
          reject(errors);
          return;
        }
        apply({ start_date: from, end_date: to });
      }}>
        <TextField id="workspace-range-start" label="از تاریخ" calendar ltr required value={start} error={fieldErrors.start} onChange={event => setStart(event.target.value)}/>
        <TextField id="workspace-range-end" label="تا تاریخ" calendar ltr required value={end} error={fieldErrors.end} onChange={event => setEnd(event.target.value)}/>
        <Button type="submit">اعمال</Button>
      </form>
    </Dialog>
  </>;
}
