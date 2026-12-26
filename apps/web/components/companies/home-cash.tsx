'use client';

import { ArrowLeftDownIcon } from '@solar-icons/react/linear/arrow-left-down';
import { ArrowRightUpIcon } from '@solar-icons/react/linear/arrow-right-up';
import { useCallback, useState } from 'react';
import { money } from '@/components/treasury/liquidity-shared';
import { Button, ButtonLink } from '@/components/ui/button';
import { ChartSurface } from '@/components/ui/chart-surface';
import { Dialog, DialogPresence } from '@/components/ui/dialog';
import { MetricNumber } from '@/components/ui/metric-number';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SectionTabs } from '@/components/ui/section-tabs';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { HomeDashboard } from '@/hooks/use-home-dashboard';
import type { DisplayUnit } from '@/lib/api/company';
import { errorMessage } from '@/lib/api/messages';
import { balanceTrendChart, checkChart, performanceChart } from '@/lib/charts/cash-balance';
import type { ChartTheme } from '@/lib/charts/studio-chart-model';
import { formatDate } from '@/lib/format';
import type { CashDay, CashHistory, CheckSchedule } from '@/lib/home-dashboard';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';

function Flow({ incoming, amount, unit, checks }: { incoming: boolean; amount: string; unit: DisplayUnit; checks?: boolean }) {
  const Icon = incoming ? ArrowLeftDownIcon : ArrowRightUpIcon;
  return <div className="flex items-center gap-2">
    <span className={`grid size-9 shrink-0 place-items-center rounded-control ${incoming ? 'bg-primary-soft text-primary' : 'bg-accent-soft text-accent'}`}>
      <Icon aria-hidden size={20} />
    </span>
    <div className="min-w-0">
      <p className="text-sm text-muted">{checks ? incoming ? 'دریافتی' : 'پرداختی' : incoming ? 'دریافت‌ها' : 'پرداخت‌ها'}</p>
      <p className="text-base font-semibold leading-snug tabular-nums wrap-anywhere">
        <MetricNumber value={formatJournalAmount(amount, unit)} /> <span className="text-xs font-normal text-muted">{unitLabel[unit]}</span>
      </p>
    </div>
  </div>;
}

function DailyMovements({ day, unit, onClose }: { day: CashDay; unit: DisplayUnit; onClose: () => void }) {
  const { company, can } = useCompany();
  return <Dialog open title={`گردش نقدی ${formatDate(day.date)}`} onClose={onClose} size="lg">
    <div className="grid gap-4">
      <div className="flex flex-wrap justify-between gap-3">
        <Flow incoming amount={day.receipts} unit={unit} />
        <Flow incoming={false} amount={day.payments} unit={unit} />
      </div>
      <p className="font-medium">ماندهٔ پایان روز {formatJournalAmount(day.balance, unit)} {unitLabel[unit]}</p>
      {day.rows.length === 0 ? <p className="text-sm text-muted">گردشی در این روز ثبت نشده است.</p> :
        <Table caption="گردش نقدی روز">
          <THead><tr><TH>سند</TH><TH>نوع گردش</TH><TH>مبلغ ({unitLabel[unit]})</TH></tr></THead>
          <tbody>{day.rows.map(row => {
            const href = can('journals', 'view') ? `/companies/${company.company_id}/journals/${row.journal_id}?version=${row.journal_version}` : undefined;
            const label = row.reference ?? 'مشاهدهٔ سند';
            const movement = BigInt(row.change_irr!);
            return <TR key={row.journal_id} detail={href}>
              <TD>{href ? <TableDataLink href={href}>{label}</TableDataLink> : row.reference ?? '—'}</TD>
              <TD>{movement < 0n ? 'پرداخت' : 'دریافت'}</TD>
              <TD>{formatJournalAmount(String(movement < 0n ? -movement : movement), unit)}</TD>
            </TR>;
          })}</tbody>
        </Table>}
    </div>
  </Dialog>;
}

function BalanceTrend({ history }: { history: CashHistory }) {
  const { days, report } = history;
  const unit = report.basis.display_unit;
  const [selected, setSelected] = useState<CashDay>();
  const title = 'ماندهٔ دفتری روزانه';
  const chart = useCallback((theme: ChartTheme) =>
    balanceTrendChart(days, unit, theme, title, days.length - 1), [days, unit]);
  return <>
    <div className="flex flex-wrap justify-between gap-3">
      <Flow incoming amount={history.receipts} unit={unit} />
      <Flow incoming={false} amount={history.payments} unit={unit} />
    </div>
    <ChartSurface compact title={title} createModel={chart}
      onPoint={point => { if (point.pointIndex !== undefined) setSelected(days[point.pointIndex]); }} />
    <DialogPresence>{selected && <DailyMovements day={selected} unit={unit} onClose={() => setSelected(undefined)} />}</DialogPresence>
  </>;
}

function CheckTrend({ schedule, base, cumulative, title }: {
  schedule: CheckSchedule; base: string; cumulative: boolean; title: string;
}) {
  const [selected, setSelected] = useState<{ date: string; checks: CheckSchedule['days'][number]['checks'] }>();
  const days = cumulative ? schedule.trend : schedule.days;
  const chart = useCallback((theme: ChartTheme) => {
    if (!cumulative) return checkChart(schedule, theme);
    const firstDue = schedule.trend.findIndex(day => day.checks.length > 0);
    return balanceTrendChart(schedule.trend, 'IRR', theme, title, firstDue);
  }, [cumulative, schedule, title]);
  return <>
    <div className="flex flex-wrap justify-between gap-3">
      <Flow checks incoming amount={schedule.receipt} unit="IRR" />
      <Flow checks incoming={false} amount={schedule.payment} unit="IRR" />
    </div>
    <ChartSurface compact title={title} createModel={chart}
      onPoint={point => { if (point.pointIndex !== undefined) setSelected(days[point.pointIndex]); }} />
    <DialogPresence>{selected && <Dialog open title={`چک‌های ${formatDate(selected.date)}`} onClose={() => setSelected(undefined)}>
      {selected.checks.length === 0 ? <p className="text-sm text-muted">در این روز چکی سررسید نمی‌شود.</p> :
      <Table caption="چک‌های سررسیدشده">
        <THead><tr><TH>شناسه</TH><TH>نوع</TH><TH>مبلغ</TH></tr></THead>
        <tbody>{selected.checks.map(check => {
          const href = `${base}/treasury/checks/${check.id}`;
          return <TR key={check.id} detail={href}>
            <TD><TableDataLink href={href}>{check.reference}</TableDataLink></TD>
            <TD>{check.direction === 'receipt' ? 'دریافتی' : 'پرداختی'}</TD>
            <TD>{money(check.amount_irr)}</TD>
          </TR>;
        })}</tbody>
      </Table>}
    </Dialog>}</DialogPresence>
  </>;
}

export function HomeCash({ dashboard }: { dashboard: HomeDashboard }) {
  const { base, dates, ledger, checks, cash, checksAllowed } = dashboard;
  const history = ledger.data?.history;
  const schedule = checks.data?.schedule;
  const cumulative = !history && !!schedule?.days.length;
  const checkTitle = cumulative ? 'خالص تجمعی چک‌ها' : 'سررسید چک‌ها';
  const showLedger = cash && (ledger.loading || ledger.error || history);
  const showChecks = checksAllowed && (checks.loading || checks.error || schedule?.days.length || !history);
  if (!showChecks && !showLedger) return null;
  const ledgerContent = showLedger && <div className="space-y-2">
    <PanelTitle actions={<span className="text-sm text-muted">۱۴ روز اخیر</span>}>ماندهٔ دفتری</PanelTitle>
    {ledger.loading ? <SkeletonRows rows={4} /> : ledger.error ?
      <ErrorState message={errorMessage(ledger.error)} action={<Button onClick={ledger.reload}>تلاش مجدد</Button>} /> :
      history && <BalanceTrend history={history} />}
    {ledger.data?.report.coverage.filter(c => c.code !== 'management_presentation').map(c =>
      <p key={c.code} className="text-xs text-muted">{c.description}</p>)}
  </div>;
  const checksContent = showChecks && <div className="space-y-2">
    <PanelTitle actions={<ButtonLink className="px-2" variant="ghost" href={`${base}/treasury/checks`}>همهٔ چک‌ها</ButtonLink>}>
      {checkTitle} <span className="text-sm font-normal text-muted">۳۰ روز آینده</span>
    </PanelTitle>
    {checks.loading ? <SkeletonRows rows={4} /> : checks.error ?
      <ErrorState message={errorMessage(checks.error)} action={<Button onClick={checks.reload}>تلاش مجدد</Button>} /> :
      schedule?.days.length ? <CheckTrend schedule={schedule} base={base} cumulative={cumulative} title={checkTitle} /> :
      <p className="text-sm text-muted">تا {formatDate(dates.checkThrough)} چک بازی ندارید.</p>}
  </div>;
  return <Panel className="min-w-0 md:p-4 @min-[44rem]:col-span-2">
    <SectionTabs label="گردش نقدی" sections={[
      { value: 'ledger', label: 'وجه نقد', content: ledgerContent || null },
      { value: 'checks', label: 'چک‌ها', content: checksContent || null },
    ]} />
  </Panel>;
}

export function Performance({ dashboard }: { dashboard: HomeDashboard }) {
  const { dates, sales, salesNow, salesBefore, profitNow, profitBefore } = dashboard;
  const resources = sales ? [salesNow, salesBefore, profitNow, profitBefore] : [profitNow, profitBefore];
  const unit = profitNow.data?.report.basis.display_unit ?? salesNow.data?.report.basis.display_unit ?? 'IRR';
  const revenue = salesNow.error ? null : salesNow.data?.amount ?? null;
  const profit = profitNow.error ? null : profitNow.data?.amount ?? null;
  const previousRevenue = salesBefore.error ? null : salesBefore.data?.amount ?? null;
  const previousProfit = profitBefore.error ? null : profitBefore.data?.amount ?? null;
  const chart = useCallback((theme: ChartTheme) => performanceChart([
    ...(sales ? [{ label: 'فروش خالص', current: revenue, previous: previousRevenue }] : []),
    { label: 'سود و زیان', current: profit, previous: previousProfit },
  ], unit, theme), [sales, revenue, previousRevenue, profit, previousProfit, unit]);
  const coverage = new Set(resources.flatMap(item => item.data?.report.coverage
    .filter(c => c.code !== 'management_presentation').map(c => c.description) ?? []));
  const hasData = [revenue, profit, previousRevenue, previousProfit].some(value => value != null);
  return <Panel className="min-w-0 space-y-2 md:p-4 @min-[44rem]:col-span-2">
    <PanelTitle actions={<span className="text-sm text-muted">{formatDate(dates.month.start_date)} تا {formatDate(dates.today)}</span>}>
      عملکرد ماه
    </PanelTitle>
    {resources.some(item => item.loading) ? <SkeletonRows rows={3} /> : hasData ?
      <ChartSurface title="مقایسهٔ عملکرد ماه" compact createModel={chart} /> :
      <p className="text-sm text-muted">عملکرد ماه نامشخص است.</p>}
    {resources.map((item, index) => item.error ?
      <ErrorState key={index} message={errorMessage(item.error)} action={<Button onClick={item.reload}>تلاش مجدد</Button>} /> : null)}
    {Array.from(coverage, message => <p key={message} className="text-xs text-warning">{message}</p>)}
  </Panel>;
}
