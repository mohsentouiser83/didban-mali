import type { DisplayUnit } from '@/lib/api/company';
import type { CheckSchedule } from '@/lib/home-dashboard';
import { barChart, barPoint } from './bar-chart';
import { amountPoint, dateLabels, lineChart } from './line-chart';
import type { ChartModel, ChartTheme } from './studio-chart-model';

export function performanceChart(
  metrics: { label: string; current: string | null; previous: string | null }[],
  unit: DisplayUnit,
  theme: ChartTheme,
): ChartModel {
  const series = (['current', 'previous'] as const).map(period => ({
    name: period === 'current' ? 'این ماه' : 'ماه قبل',
    color: period === 'current' ? theme.primary : theme.analytical,
    points: metrics.map((metric, pointIndex) => {
      const raw = metric[period];
      return barPoint(metric.label, raw, unit, {
        pointIndex, value: raw === null ? null : Number(raw) / (unit === 'IRT' ? 10 : 1),
      });
    }),
  }));
  return barChart(theme, metrics.map(metric => metric.label), series);
}

export function checkChart(schedule: CheckSchedule, theme: ChartTheme): ChartModel {
  const { days } = schedule;
  const labels = dateLabels(days.map(day => day.date));
  const series = (['receipt', 'payment'] as const).map(direction => ({
    name: direction === 'receipt' ? 'دریافتی' : 'پرداختی',
    color: direction === 'receipt' ? theme.primary : theme.accent,
    points: days.map((day, pointIndex) => amountPoint(day.date, String(day[direction]), 'IRR', {
      pointIndex, value: Number(day[direction]),
    })),
  }));
  return barChart(theme, labels, series, { legend: false });
}

export function balanceTrendChart(
  days: { date: string; balance: string }[], unit: DisplayUnit, theme: ChartTheme, name: string, guideIndex: number,
): ChartModel {
  const dates = days.map(day => day.date);
  const points = days.map((day, pointIndex) => amountPoint(day.date, day.balance, unit, {
    pointIndex, value: Number(day.balance) / (unit === 'IRT' ? 10 : 1),
  }));
  return lineChart(theme, dates, [{ name, points }], { guideIndex, compact: true });
}
