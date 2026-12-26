import type { LineSeriesOption } from 'echarts';

import type { DisplayUnit } from '@/lib/api/company';
import { formatDate } from '@/lib/format';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';

import { chartGrid, chartLegend, chartText, compactValue, seriesColor } from './chart-style';
import { categoryAxis, valueAxis, type ChartDatum, type ChartModel, type ChartPoint, type ChartTheme } from './studio-chart-model';

const shortDate = new Intl.DateTimeFormat('fa-IR-u-ca-persian', { day: 'numeric', month: 'long', timeZone: 'UTC' });
const weekday = new Intl.DateTimeFormat('fa-IR-u-ca-persian', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' });
const fullWeekday = new Intl.DateTimeFormat('fa-IR-u-ca-persian', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });

export function dateLabels(dates: string[]) {
  const days = dates.map(date => shortDate.format(new Date(date)));
  return new Set(days).size === new Set(dates).size ? days : dates.map(formatDate);
}

export function amountPoint(date: string, raw: string | null, unit: DisplayUnit, datum: ChartDatum): ChartPoint {
  const day = weekday.format(new Date(date));
  const amount = raw == null ? 'ناموجود' : formatJournalAmount(raw, unit);
  return {
    datum,
    label: `${fullWeekday.format(new Date(date))}، ${amount}${raw == null ? '' : ` ${unitLabel[unit]}`}`,
    detail: { caption: day, amount },
  };
}

function compactTicks(length: number) {
  const intervals = Math.min(4, length - 1);
  const ticks = new Set(Array.from({ length: intervals + 1 }, (_, index) =>
    Math.round(index * (length - 1) / intervals)));
  return (index: number) => ticks.has(index);
}

export function lineAxes(theme: ChartTheme, labels: string[], top = 56, compact = false) {
  return {
    grid: chartGrid(top),
    xAxis: {
      ...categoryAxis({ theme }, labels), boundaryGap: labels.length === 1, axisLine: { show: false },
      axisLabel: {
        color: theme.muted, margin: 12, hideOverlap: true, showMaxLabel: true,
        interval: compact && labels.length > 1 ? compactTicks(labels.length) : undefined,
      },
    },
    yAxis: {
      ...valueAxis({ theme, format: compactValue }), position: 'right' as const, scale: true,
    },
  };
}

export function lineSeries(theme: ChartTheme, name: string, data: ChartDatum[], color: string, fill = true, width = 3): LineSeriesOption {
  return {
    type: 'line', name, data, connectNulls: false, smooth: 0.4, smoothMonotone: 'x',
    showSymbol: true, symbol: 'circle', symbolSize: 6,
    itemStyle: { color }, lineStyle: { width, color, cap: 'round' },
    emphasis: { scale: false, itemStyle: { borderWidth: 3, borderColor: theme.surface } },
    areaStyle: fill ? {
      origin: 'start', opacity: 0.16,
      color: {
        type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
        colorStops: [{ offset: 0, color }, { offset: 1, color: theme.surface }],
      },
    } : undefined,
  };
}

export function lineChart(
  theme: ChartTheme, dates: string[], lines: { name: string; points: ChartPoint[] }[],
  options: { guideIndex?: number; compact?: boolean } = {},
): ChartModel {
  const series = lines.map((line, index) => ({ ...line, color: seriesColor(theme, index) }));
  const multiple = series.length > 1;
  const first = series.find(line => line.points.some(point => point.datum.value != null)) ?? series[0];
  const last = first.points.findLastIndex(point => point.datum.value != null);
  return {
    track: { series, guideIndex: options.guideIndex ?? Math.max(0, last) },
    option: {
      textStyle: chartText(theme),
      ...lineAxes(theme, dateLabels(dates), multiple ? 112 : 56, options.compact),
      legend: chartLegend(theme, multiple),
      tooltip: { show: false },
      series: series.map(line => ({
        ...lineSeries(theme, line.name, line.points.map(point => point.datum), line.color, true, options.compact ? 2 : 3),
        // A point surrounded by gaps has no segment to draw.
        symbolSize: (_, { dataIndex }) => line.points[dataIndex - 1]?.datum.value == null && line.points[dataIndex + 1]?.datum.value == null ? 7 : 0,
      })),
    },
  };
}
