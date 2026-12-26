import type { TreasuryCheck } from './api/credit-instruments';
import type { WorkCase } from './api/finance-work';
import type { OpenItem } from './api/stage-two';
import type { StandardReport, StandardReportRow } from './api/standard-reports';
import { workKindLabels } from './finance-work-format';
import { isoToJalali, jalaliMonthLength, jalaliToIso } from './jalali';
import { journalDateInput, journalDateToIso } from './journal-format';

function shift(day: string, days: number) {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function dashboardDates() {
  const today = journalDateToIso(journalDateInput())!;
  const { year, month, day } = isoToJalali(today)!;
  const previous = month === 1 ? { year: year - 1, month: 12 } : { year, month: month - 1 };
  const comparison = day <= jalaliMonthLength(previous.year, previous.month) ? {
    start_date: jalaliToIso({ ...previous, day: 1 })!,
    end_date: jalaliToIso({ ...previous, day })!,
  } : null;
  return {
    today,
    through: shift(today, 7),
    checkThrough: shift(today, 30),
    history: { start_date: shift(today, -13), end_date: today },
    month: { start_date: jalaliToIso({ year, month, day: 1 })!, end_date: today },
    comparison,
  };
}

export type DashboardDates = ReturnType<typeof dashboardDates>;
export function checkSchedule(checks: TreasuryCheck[], today: string, through: string) {
  const days = new Map<string, { date: string; receipt: bigint; payment: bigint; checks: TreasuryCheck[] }>();
  for (const check of checks) {
    if (check.due_date <= today || check.due_date > through) continue;
    const date = check.due_date;
    const day = days.get(date) ?? { date, receipt: 0n, payment: 0n, checks: [] };
    day[check.direction] += BigInt(check.amount_irr);
    day.checks.push(check);
    days.set(date, day);
  }
  const schedule = Array.from(days.values());
  let net = 0n;
  const trend = [];
  for (let date = shift(today, 1); date <= through; date = shift(date, 1)) {
    const day = days.get(date);
    if (day) net += day.receipt - day.payment;
    trend.push({ date, balance: String(net), checks: day?.checks ?? [] });
  }
  return {
    days: schedule,
    trend,
    receipt: String(schedule.reduce((sum, day) => sum + day.receipt, 0n)),
    payment: String(schedule.reduce((sum, day) => sum + day.payment, 0n)),
  };
}

export type CheckSchedule = ReturnType<typeof checkSchedule>;
export type CashDay = {
  date: string;
  balance: string;
  receipts: string;
  payments: string;
  rows: StandardReportRow[];
};

// Cash-flow details are signed net movements per posted journal. The summary
// also includes subtotals, so only dated journal rows contribute to the trend.
export function cashHistory(report: StandardReport) {
  const opening = report.sections[0]?.rows.find(row => row.opening_irr !== null);
  if (!opening || opening.opening_irr === null || report.coverage.some(c => c.code === 'missing_period')) return null;
  const byDay = new Map<string, StandardReportRow[]>();
  for (const section of report.sections.slice(1)) {
    for (const row of section.rows) {
      if (!row.document_date || !row.journal_id || row.change_irr === null) return null;
      const rows = byDay.get(row.document_date) ?? [];
      rows.push(row);
      byDay.set(row.document_date, rows);
    }
  }
  let balance = BigInt(opening.opening_irr);
  let receipts = 0n;
  let payments = 0n;
  const days: CashDay[] = [];
  for (let date = report.basis.start_date; date <= report.basis.end_date; date = shift(date, 1)) {
    const rows = byDay.get(date) ?? [];
    let incoming = 0n;
    let outgoing = 0n;
    for (const row of rows) {
      const change = BigInt(row.change_irr!);
      if (change > 0n) incoming += change;
      else outgoing -= change;
    }
    receipts += incoming;
    payments += outgoing;
    balance += incoming - outgoing;
    days.push({ date, balance: String(balance), receipts: String(incoming), payments: String(outgoing), rows });
  }
  if (String(balance) !== opening.closing_irr) return null;
  return { days, receipts: String(receipts), payments: String(payments), report };
}

export type CashHistory = NonNullable<ReturnType<typeof cashHistory>>;

export function monthlyAmount(report: StandardReport) {
  const summary = report.sections[0]?.rows;
  const amount = report.kind === 'sales' ? summary?.[0]?.change_irr : summary?.at(-1)?.change_irr;
  return {
    report,
    amount: report.coverage.some(c => c.code === 'missing_period') ? null : amount ?? null,
  };
}

type MonthlyAmount = ReturnType<typeof monthlyAmount>;

export function monthlyChange(current?: MonthlyAmount, previous?: MonthlyAmount) {
  if (current?.amount == null || previous?.amount == null) return null;
  if (current.report.policy_version !== previous.report.policy_version) return null;
  if ([current, previous].some(item => item.report.coverage.some(c => c.code !== 'management_presentation'))) return null;
  const base = BigInt(previous.amount);
  if (base <= 0n) return null;
  const difference = BigInt(current.amount) - base;
  const magnitude = difference < 0n ? -difference : difference;
  // Round the relative change to tenths of a percent using exact rial amounts.
  const tenths = (magnitude * 1000n + base / 2n) / base;
  if (tenths === 0n && difference !== 0n) return null;
  const percent = new Intl.NumberFormat('fa-IR').format(tenths / 10n);
  const fraction = tenths % 10n;
  return {
    direction: difference > 0n ? 'up' : difference < 0n ? 'down' : 'flat',
    percent: fraction ? `${percent}٫${fraction.toLocaleString('fa-IR')}` : percent,
  };
}

export function monthlyEvidencePath(id: string, report: StandardReport) {
  const { start_date, end_date } = report.basis;
  const query = new URLSearchParams({ start_date, end_date, source_version: report.source_version });
  return `/api/companies/${id}/standard-reports/${report.kind}?${query}`;
}

export function dueTotal(items: OpenItem[], { today, through }: DashboardDates) {
  const due = items.filter(item => item.due_date && item.due_date > today && item.due_date <= through);
  const incomplete = items.some(item => !item.due_date) || due.some(item => item.currency_code && item.currency_code !== 'IRR');
  const amount = due.reduce((total, item) => total + BigInt(item.open_irr), 0n);
  return { amount: String(amount), incomplete, count: due.length };
}

type Task = { href: string; label: string; date: string; amount: string | null };
export function todayTasks(
  base: string, today: string, cases: WorkCase[], receipts: OpenItem[], payments: OpenItem[], checks: TreasuryCheck[],
) {
  const tasks: Task[] = [];
  const assigned = new Set<string>();
  for (const item of cases) {
    if (item.current.due_on > today) continue;
    const source = item.evidence.source;
    if (source.source_id && ['payment_due', 'collection_due', 'collection_followup'].includes(source.kind)) {
      assigned.add(source.source_id);
    }
    tasks.push({
      href: `${base}/finance-work?mine=true&case=${item.id}`,
      label: workKindLabels[source.kind], date: item.current.due_on, amount: item.evidence.expected_irr,
    });
  }
  for (const [direction, items] of [['receivables', receipts], ['payables', payments]] as const) {
    for (const item of items) {
      if (!item.due_date || item.due_date > today || assigned.has(item.invoice_id)) continue;
      tasks.push({
        href: `${base}/treasury/${direction}?as_of=${today}&invoice=${item.invoice_id}`,
        label: `${direction === 'receivables' ? 'وصول از' : 'پرداخت به'} ${item.counterparty_name}`,
        date: item.due_date, amount: item.open_irr,
      });
    }
  }
  for (const check of checks) {
    if (check.due_date !== today) continue;
    tasks.push({
      href: `${base}/treasury/checks/${check.id}`,
      label: `${check.direction === 'receipt' ? 'چک دریافتی' : 'چک پرداختی'} · ${check.reference}`,
      date: check.due_date, amount: check.amount_irr,
    });
  }
  const magnitude = (amount: string | null) => {
    const value = BigInt(amount ?? '0');
    return value < 0n ? -value : value;
  };
  return tasks.sort((a, b) => {
    const urgency = a.date.localeCompare(b.date);
    if (urgency) return urgency;
    const delta = magnitude(b.amount) - magnitude(a.amount);
    return delta > 0n ? 1 : delta < 0n ? -1 : a.href.localeCompare(b.href);
  }).slice(0, 5);
}
