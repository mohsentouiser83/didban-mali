import { useCompany } from '@/components/workspace/company-access-provider';
import { liquidityModules } from '@/components/treasury/liquidity-shared';
import { creditInstrumentsApi, type TreasuryCheck } from '@/lib/api/credit-instruments';
import { financeWorkApi, type WorkCase } from '@/lib/api/finance-work';
import { liquidityApi } from '@/lib/api/liquidity';
import { stageTwoApi } from '@/lib/api/stage-two';
import { standardReportsApi } from '@/lib/api/standard-reports';
import { cashHistory, checkSchedule, dashboardDates, dueTotal, monthlyAmount, monthlyChange, todayTasks } from '@/lib/home-dashboard';
import { settlementDirections } from '@/lib/treasury-navigation';
import { useResource } from './use-resource';

async function upcomingChecks(id: string, today: string, through: string, signal: AbortSignal) {
  const checks: TreasuryCheck[] = [];
  const limit = 250;
  for (let offset = 0; ; offset += limit) {
    const query = new URLSearchParams({ due_from: today, due_through: through, limit: String(limit), offset: String(offset) });
    const page = await creditInstrumentsApi.checks(id, query, signal);
    checks.push(...page.filter(check => ['registered', 'outstanding', 'presented'].includes(check.status)));
    if (page.length < limit) return checks.sort((a, b) => a.due_date.localeCompare(b.due_date));
  }
}

async function myWork(id: string, signal: AbortSignal) {
  const cases: WorkCase[] = [];
  const limit = 100;
  for (let offset = 0; ; offset += limit) {
    const page = await financeWorkApi.list(id, { mine: true, offset, limit }, signal);
    cases.push(...page);
    if (page.length < limit) return cases;
  }
}

function useMonthlyReport(id: string, kind: 'sales' | 'profit-and-loss', range: ReturnType<typeof dashboardDates>['comparison']) {
  const query = range ? new URLSearchParams(range).toString() : '';
  return useResource(range ? `home:${id}:${kind}:${query}` : null, async signal =>
    monthlyAmount(await standardReportsApi.read(id, kind, query, signal)));
}

export function useHomeDashboard() {
  const { company: { company_id: id }, can } = useCompany();
  const dates = dashboardDates();
  const { today, checkThrough, history, month, comparison } = dates;
  const base = `/companies/${id}`;
  const key = `home:${id}:${today}`;
  const directions = settlementDirections(can);
  const cash = liquidityModules.every(module => can(module, 'view'));
  const forecastAllowed = cash && directions.length === 2 && can('checks', 'view');
  const reports = can('reports', 'view');
  const sales = reports && can('sales', 'view');
  const workAllowed = reports && can('finance_work_cases', 'view');
  const checksAllowed = can('checks', 'view');
  const balance = useResource(cash ? `${key}:balance:${forecastAllowed}` : null, async signal => {
    if (forecastAllowed) {
      const forecast = await liquidityApi.forecast(id, today, signal);
      return { position: forecast.opening, forecast };
    }
    return { position: await liquidityApi.balances(id, today, signal), forecast: null };
  });
  const ledger = useResource(cash ? `${key}:cash-flow` : null, async signal => {
    const report = await standardReportsApi.read(id, 'cash-flow', new URLSearchParams(history).toString(), signal);
    return { history: cashHistory(report), report };
  });
  const receivables = useResource(directions.includes('receipt') ? `${key}:receivables` : null, signal =>
    stageTwoApi.openItems(id, 'receipt', new URLSearchParams({ as_of: today }), signal));
  const payables = useResource(directions.includes('payment') ? `${key}:payables` : null, signal =>
    stageTwoApi.openItems(id, 'payment', new URLSearchParams({ as_of: today }), signal));
  const checks = useResource(checksAllowed ? `${key}:checks` : null, async signal => {
    const rows = await upcomingChecks(id, today, checkThrough, signal);
    return { rows, schedule: checkSchedule(rows, today, checkThrough) };
  });
  const work = useResource(workAllowed ? `${key}:work` : null, signal => myWork(id, signal));
  const salesNow = useMonthlyReport(id, 'sales', sales ? month : null);
  const salesBefore = useMonthlyReport(id, 'sales', sales ? comparison : null);
  const profitNow = useMonthlyReport(id, 'profit-and-loss', reports ? month : null);
  const profitBefore = useMonthlyReport(id, 'profit-and-loss', reports ? comparison : null);
  const taskSources = [work, receivables, payables, checks];
  const taskErrors = taskSources.filter(source => source.error);
  const tasksLoading = taskSources.some(source => source.loading);
  const tasks = todayTasks(base, today, work.data ?? [], receivables.data ?? [], payables.data ?? [], checks.data?.rows ?? []);
  return {
    id, base, dates, balance, ledger, checks, work, tasks, tasksLoading, taskErrors,
    cash, reports, sales, workAllowed, checksAllowed, directions,
    receivables, payables,
    receiptTotal: receivables.data && dueTotal(receivables.data, dates),
    paymentTotal: payables.data && dueTotal(payables.data, dates),
    salesNow, salesBefore, profitNow, profitBefore,
    salesChange: salesBefore.error || salesBefore.loading ? null : monthlyChange(salesNow.data, salesBefore.data),
    profitChange: profitBefore.error || profitBefore.loading ? null : monthlyChange(profitNow.data, profitBefore.data),
  };
}

export type HomeDashboard = ReturnType<typeof useHomeDashboard>;
