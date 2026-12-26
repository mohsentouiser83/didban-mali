'use client';

import { ArrowLeftDownIcon } from '@solar-icons/react/linear/arrow-left-down';
import { ArrowRightUpIcon } from '@solar-icons/react/linear/arrow-right-up';
import { BillCheckIcon } from '@solar-icons/react/linear/bill-check';
import { ChartIcon } from '@solar-icons/react/linear/chart';
import { ChecklistIcon } from '@solar-icons/react/linear/checklist';
import { DocumentsIcon } from '@solar-icons/react/linear/documents';
import { GraphUpIcon } from '@solar-icons/react/linear/graph-up';
import { WalletMoneyIcon } from '@solar-icons/react/linear/wallet-money';
import type { Icon } from '@solar-icons/react/lib/types';
import { useState, type ReactNode } from 'react';
import { useEvidenceActions } from '@/components/financial-review/evidence-link';
import { liquidityLabel, money } from '@/components/treasury/liquidity-shared';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog, DialogPresence } from '@/components/ui/dialog';
import { DashboardMetric } from '@/components/ui/metric-card';
import { MetricNumber } from '@/components/ui/metric-number';
import { NavigationLink } from '@/components/ui/navigation-motion';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, SkeletonRows } from '@/components/ui/states';
import { useHomeDashboard, type HomeDashboard as Dashboard } from '@/hooks/use-home-dashboard';
import type { Resource } from '@/hooks/use-resource';
import type { DisplayUnit } from '@/lib/api/company';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { monthlyEvidencePath } from '@/lib/home-dashboard';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';
import { HomeCash, Performance } from './home-cash';

type LoadState = Pick<Resource<unknown>, 'loading' | 'error' | 'reload'>;

function LoadFailure({ resource }: { resource: LoadState }) {
  return <div role="alert" className="grid gap-1 text-sm text-danger">
    {errorMessage(resource.error)}
    <Button variant="ghost" onClick={resource.reload}>تلاش مجدد</Button>
  </div>;
}

function AmountCard({ label, icon, resource, amount, unit = 'IRR', note, href, onClick }: {
  label: string;
  icon: Icon;
  resource: LoadState;
  amount?: string | null;
  unit?: DisplayUnit;
  note?: ReactNode;
  href?: string;
  onClick?: () => void;
}) {
  const value = amount == null ? 'نامشخص' : formatJournalAmount(amount, unit);
  const failed = Boolean(resource.error);
  return <DashboardMetric label={label} icon={icon} value={value}
    href={failed ? undefined : href} onClick={failed ? undefined : onClick}
    note={failed || resource.loading ? null : note}>
    {failed ? <LoadFailure resource={resource} /> : resource.loading ? <SkeletonRows rows={1} /> :
      amount == null ? value : <>
        <MetricNumber value={value} /> <span className="text-xs font-normal text-muted">{unitLabel[unit]}</span>
      </>}
  </DashboardMetric>;
}

function MonthlyCard({ id, label, icon, current, change }: {
  id: string;
  label: string;
  icon: Icon;
  current: Dashboard['salesNow'];
  change: Dashboard['salesChange'];
}) {
  const report = current.data?.report;
  const { actions, dialog } = useEvidenceActions(id, [{ path: report ? monthlyEvidencePath(id, report) : null }]);
  const limits = report?.coverage.filter(c => c.code !== 'management_presentation') ?? [];
  const period = report && <>{formatDate(report.basis.start_date)} تا {formatDate(report.basis.end_date)}</>;
  return <>
    <AmountCard label={label} icon={icon} resource={current} amount={current.data?.amount}
      unit={report?.basis.display_unit} onClick={actions[0]?.onSelect}
      note={limits.length ? <span className="text-warning">{limits.map(c => c.description).join(' · ')}</span> :
        change && change.direction !== 'flat' ? <span className={change.direction === 'up' ? 'text-success' : 'text-accent'}>
          {change.percent}٪ {change.direction === 'up' ? 'افزایش' : 'کاهش'} نسبت به بازهٔ مشابه ماه قبل
        </span> : period} />
    {dialog}
  </>;
}

function DueCard({ receipt, dashboard }: { receipt: boolean; dashboard: Dashboard }) {
  const total = receipt ? dashboard.receiptTotal : dashboard.paymentTotal;
  const path = receipt ? 'receivables' : 'payables';
  return <AmountCard label={receipt ? 'مطالبات ۷ روز آینده' : 'بدهی ۷ روز آینده'}
    icon={receipt ? ArrowLeftDownIcon : ArrowRightUpIcon}
    resource={receipt ? dashboard.receivables : dashboard.payables} amount={total?.amount}
    href={`${dashboard.base}/treasury/${path}?as_of=${dashboard.dates.today}`}
    note={total?.incomplete ? <span className="text-warning">پوشش ناقص · سررسید نامشخص یا مبلغ ارزی</span> :
      total && `${toPersianDigits(String(total.count))} مورد تا ${formatDate(dashboard.dates.through)}`} />;
}

function TaskList({ dashboard, details = false }: { dashboard: Dashboard; details?: boolean }) {
  const { dates, tasks, tasksLoading, taskErrors } = dashboard;
  return <>
    {taskErrors.map((source, index) => <LoadFailure key={index} resource={source} />)}
    {tasksLoading ? <SkeletonRows rows={3} /> : tasks.length ? <ul className="divide-y divide-border">
      {tasks.map(task => <li key={task.href}>
        <NavigationLink href={task.href} className="flex min-h-11 flex-wrap items-center gap-2 rounded-control px-1 py-2 hover:bg-field">
          <span aria-hidden className="size-3 shrink-0 rounded-full border border-muted/60" />
          <span className="min-w-0 flex-1 text-sm wrap-anywhere">{task.label}</span>
          {details && <span className="text-sm font-medium">{money(task.amount)}</span>}
          <span className="shrink-0 text-xs text-muted">{task.date === dates.today ? 'امروز' : formatDate(task.date)}</span>
        </NavigationLink>
      </li>)}
    </ul> : !taskErrors.length && <p className="py-3 text-sm text-muted">کاری برای امروز یا روزهای گذشته ندارید.</p>}
  </>;
}

function TodayCard({ dashboard }: { dashboard: Dashboard }) {
  const { base, dates, workAllowed, tasks, tasksLoading, taskErrors } = dashboard;
  const [open, setOpen] = useState(false);
  const count = taskErrors.length && !tasks.length ? 'نامشخص' : toPersianDigits(String(tasks.length));
  return <>
    <DashboardMetric label="کارهای امروز" icon={ChecklistIcon} value={count} onClick={() => setOpen(true)}
      note={taskErrors.length ? <span className="text-warning">فهرست ناقص</span> : formatDate(dates.today)}>
      {tasksLoading ? <SkeletonRows rows={1} /> : count === 'نامشخص' ? count : <MetricNumber count value={count} />}
    </DashboardMetric>
    <DialogPresence>{open && <Dialog open title="کارهای امروز" onClose={() => setOpen(false)}
      footer={workAllowed ? <ButtonLink href={`${base}/finance-work?mine=true`}>صف کارهای مالی</ButtonLink> : undefined}>
      <TaskList dashboard={dashboard} details />
    </Dialog>}</DialogPresence>
  </>;
}

function QuickLinks({ dashboard }: { dashboard: Dashboard }) {
  const { base, dates, balance, checksAllowed, workAllowed } = dashboard;
  const projection = balance.data?.forecast?.baseline;

  return <Panel className="min-w-0 space-y-3 md:p-4">
    <PanelTitle>دسترسی سریع</PanelTitle>
    <div className="grid gap-2">
      {projection && <NavigationLink href={`${base}/treasury/liquidity/forecast?as_of=${dates.today}`}
        className="grid min-h-11 gap-1 rounded-control bg-canvas px-3 py-2 text-sm font-medium hover:bg-field">
        <span className="flex items-center gap-2"><GraphUpIcon aria-hidden size={16} />پیش‌بینی ۳۰ روزه</span>
        {projection.first_floor_shortfall && <span className="text-xs text-warning">
          کسری حداقل عملیاتی · {formatDate(projection.first_floor_shortfall.day)} · {money(projection.first_floor_shortfall.amount_irr)}
        </span>}
        {projection.first_negative_cash && <span className="text-xs text-danger">
          کسری نقد · {formatDate(projection.first_negative_cash.day)} · {money(projection.first_negative_cash.amount_irr)}
        </span>}
        {projection.closing_irr === null && <span className="text-xs text-warning">کسری نامشخص · پوشش ناقص</span>}
      </NavigationLink>}
      {checksAllowed && <ButtonLink variant="ghost" className="justify-start bg-canvas px-3 text-foreground"
        icon={<BillCheckIcon aria-hidden size={16} />} href={`${base}/treasury/checks`}>چک‌ها</ButtonLink>}
      {workAllowed && <ButtonLink variant="ghost" className="justify-start bg-canvas px-3 text-foreground"
        icon={<ChecklistIcon aria-hidden size={16} />} href={`${base}/finance-work?mine=true`}>صف کارهای مالی</ButtonLink>}
      <ButtonLink variant="ghost" className="justify-start bg-canvas px-3 text-foreground"
        icon={<DocumentsIcon aria-hidden size={16} />} href={`${base}/reports`}>گزارش‌ها</ButtonLink>
    </div>
  </Panel>;
}

export function HomeDashboard() {
  const dashboard = useHomeDashboard();
  const { id, base, dates, cash, directions, checksAllowed, workAllowed, reports, sales, balance, ledger } = dashboard;
  const showTasks = workAllowed || checksAllowed || directions.length > 0;
  if (!cash && !showTasks && !reports) return <Panel><EmptyState title="شاخصی در دسترس شما نیست" /></Panel>;
  const position = balance.data?.position;
  const limitations = position?.coverage_limits.map(liquidityLabel) ?? [];
  const cashNote = limitations.length ? limitations.join(' · ') :
    ledger.data && !ledger.data.history ? 'ماندهٔ دفتری نامشخص' : null;
  return <div className="@container min-w-0" aria-label="داشبورد پیش‌فرض">
    <div className="grid min-w-0 gap-3 @min-[29rem]:grid-cols-2 @min-[44rem]:grid-cols-3">
      {cash && <AmountCard label="وجه قابل‌استفاده" icon={WalletMoneyIcon} resource={balance}
        amount={position?.usable_irr} href={`${base}/treasury/liquidity?as_of=${dates.today}`}
        note={cashNote ? <span className="text-warning">{cashNote}</span> : formatDate(dates.today)} />}
      {sales && <MonthlyCard id={id} label="فروش خالص ماه" icon={GraphUpIcon}
        current={dashboard.salesNow} change={dashboard.salesChange} />}
      {reports && <MonthlyCard id={id} label="سود و زیان ماه" icon={ChartIcon}
        current={dashboard.profitNow} change={dashboard.profitChange} />}
      {directions.includes('receipt') && <DueCard receipt dashboard={dashboard} />}
      {directions.includes('payment') && <DueCard receipt={false} dashboard={dashboard} />}
      {showTasks && <TodayCard dashboard={dashboard} />}
    </div>
    <div className="mt-4 grid min-w-0 gap-3 @min-[44rem]:grid-cols-3">
      {(cash || checksAllowed) && <HomeCash dashboard={dashboard} />}
      {showTasks && <Panel className="min-w-0 space-y-2 md:p-4">
        <PanelTitle>کارهای امروز</PanelTitle>
        <TaskList dashboard={dashboard} />
      </Panel>}
      {reports && <Performance dashboard={dashboard} />}
      {reports && <QuickLinks dashboard={dashboard} />}
    </div>
  </div>;
}
