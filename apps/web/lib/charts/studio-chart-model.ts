import type { EChartsOption, SeriesOption } from 'echarts';

import type { StudioChartPoint, StudioDataset, StudioWidget } from '@/lib/api/report-studio';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';
import { provinceLabel } from '@/lib/report-widget-catalog';
import { chartGrid, chartLegend, chartText, compactValue, palette } from './chart-style';

export type ChartTheme = { primary: string; soft: string; analytical: string; accent: string; foreground: string; muted: string; border: string; surface: string; canvas: string; danger: string; warning: string; success: string; font: string };
export type ChartDatum = { name?: string; value: number | string | null | (number | string | null)[]; pointIndex?: number; itemStyle?: { color?: string }; group?: string; pivot?: string };
export type ChartPoint = { datum: ChartDatum; label: string; detail: { caption: string; amount: string; unit?: string } };
export type ChartSeries = { name: string; color: string; points: ChartPoint[] };
export type ChartModel = {
  option?: EChartsOption;
  limitation?: string;
  describe?: (item: ChartDatum) => string;
  track?: { series: ChartSeries[]; guideIndex: number; bars?: boolean; horizontal?: boolean; legend?: boolean };
};
export type ChartContext = {
  dataset: StudioDataset; widget: StudioWidget; theme: ChartTheme;
  values: (point: StudioChartPoint, measure?: number) => number | null;
  pointName: (point: StudioChartPoint) => string;
  unit: string;
  format: (value: number | string) => string;
  measures: string[];
};

export function chartContext(dataset: StudioDataset, widget: StudioWidget, theme: ChartTheme): ChartContext {
  const unit = dataset.basis.display_unit;
  return {
    dataset, widget, theme,
    values: (point, measure = 0) => {
      const key = dataset.measures[measure]?.key;
      const raw = key ? point.values_irr[key] : null;
      if (raw == null) return null;
      const numeric = Number(raw) / (unit === 'IRT' ? 10 : 1);
      return Number.isFinite(numeric) ? numeric : null;
    },
    pointName: (point) => {
      const label = widget.group_by === 'document_date' && point.document_date ? formatDate(point.document_date) : point.label;
      const series = widget.pivot_by === 'document_date' && point.document_date ? formatDate(point.document_date) : point.series;
      return series ? `${label} · ${series}` : label;
    },
    unit: unitLabel[unit],
    format: compactValue,
    measures: dataset.measures.map((measure) => measure.label),
  };
}

export function pointDescription(ctx: ChartContext, item: ChartDatum) {
  const { dataset, unit } = ctx;
  const point = item.pointIndex === undefined ? undefined : dataset.points[item.pointIndex];
  if (!point) return '';
  return [ctx.pointName(point), ...dataset.measures.map(({ key, label }) => {
    const name = ctx.widget.source === 'checks' && !ctx.widget.formula && key === 'closing_irr' ? 'مبلغ چک' : label;
    const value = point.values_irr[key];
    return `${name}  ${value == null ? 'ناموجود' : `${formatJournalAmount(value, dataset.basis.display_unit)} ${unit}`}`;
  })].join('\n');
}

export function chartBase(ctx: ChartContext): EChartsOption {
  const { theme, dataset, unit } = ctx;
  const tooltipText = {
    ...chartText(theme), align: 'right' as const, lineHeight: 22,
    rich: { amount: { color: theme.primary, fontWeight: 600, fontSize: 14, fontFamily: theme.font } },
  };
  return {
    color: palette(theme),
    textStyle: chartText(theme),
    aria: {
      enabled: true,
      label: { description: `${dataset.title}، ${unit}، ${toPersianDigits(String(dataset.points.length))} ردیف داده` },
      decal: {
        show: dataset.measures.length > 1 || !!ctx.widget.pivot_by || dataset.chart === 'donut',
        decals: [{ color: 'rgba(255,255,255,0.12)', dashArrayX: [1, 0], dashArrayY: [2, 6], rotation: Math.PI / 4 },
          { color: 'rgba(255,255,255,0.12)', symbol: 'circle', dashArrayX: [3, 5], dashArrayY: [3, 5] }],
      },
    },
    tooltip: { trigger: 'item', renderMode: 'richText', confine: true, shadowBlur: 0, backgroundColor: theme.soft,
      padding: [8, 12], borderRadius: 8, borderWidth: 0, borderColor: theme.soft, shadowColor: 'transparent', textStyle: tooltipText,
      formatter: (raw) => {
        const params = Array.isArray(raw) ? raw : [raw];
        return params.map((item) => {
          const detail = item.data as ChartDatum | undefined;
          const description = detail && pointDescription(ctx, detail);
          if (description) return description.replace(/  ([^\n]+)/g, '  {amount|$1}');
          const values = Array.isArray(item.value) ? item.value : [item.value];
          return `${item.name || item.seriesName || ''}  {amount|${values.map(value => typeof value === 'number' ? ctx.format(value) : value ?? '—').join(' · ')}}`;
        }).join('\n');
      } },
    grid: chartGrid(),
    legend: chartLegend(theme, true),
  };
}

export function categoryAxis(ctx: Pick<ChartContext, 'theme'>, labels: string[]) {
  return { type: 'category' as const, data: labels, axisTick: { show: false }, axisLine: { show: false }, axisLabel: { color: ctx.theme.muted, margin: 12, width: 90, overflow: 'truncate' as const, hideOverlap: true } };
}
export function valueAxis(ctx: Pick<ChartContext, 'theme' | 'format'>, name?: string) {
  return {
    type: 'value' as const, name, nameTextStyle: { color: ctx.theme.muted }, splitNumber: 3,
    axisLabel: { color: ctx.theme.muted, formatter: ctx.format, hideOverlap: true, margin: 10 },
    splitLine: { lineStyle: { color: ctx.theme.border, type: 'dashed' as const } },
  };
}
export function cartesian(ctx: ChartContext, labels: string[], series: SeriesOption[], horizontal = false): EChartsOption {
  const category = categoryAxis(ctx, labels);
  return { grid: chartGrid(), xAxis: horizontal ? valueAxis(ctx, ctx.unit) : category,
    yAxis: horizontal ? { ...category, inverse: true, position: 'right' } : { ...valueAxis(ctx, ctx.unit), position: 'right' }, series };
}

export function rowData(ctx: ChartContext, measure = 0): ChartDatum[] {
  return ctx.dataset.points.map((point, index) => ({ name: ctx.pointName(point), value: ctx.values(point, measure), pointIndex: index }));
}

export function dateSeries(ctx: ChartContext) {
  // Chronological axes use server dates. Missing dates have no position, and missing values retain a gap.
  const rows = ctx.dataset.points.flatMap((point, index) => point.document_date ? [{ point, index, date: point.document_date }] : []);
  const dates = [...new Set(rows.map(({ date }) => date))].sort();
  const dimension = (point: StudioChartPoint) => ctx.widget.group_by === 'document_date' ? point.series : ctx.widget.pivot_by === 'document_date' ? point.label : null;
  const groups = [...new Set(rows.map(({ point }) => dimension(point)))];
  const duplicate = rows.length !== new Set(rows.map(({ point, date }) => JSON.stringify([dimension(point), date]))).size;
  if (duplicate) {
    const ordered = [...rows].sort((a, b) => a.date.localeCompare(b.date));
    return { dates: ordered.map(({ date }) => date), groups: [{ name: null, indices: ordered.map(({ index }) => index) }], duplicate };
  }
  const indexed = new Map(rows.map(({ point, index, date }) => [JSON.stringify([dimension(point), date]), index]));
  return { dates, groups: groups.map((name) => ({ name, indices: dates.map((date) => indexed.get(JSON.stringify([name, date])) ?? null) })), duplicate };
}

export function groupSeries(ctx: ChartContext) {
  const points = ctx.dataset.points;
  if (!ctx.widget.pivot_by) return { labels: points.map(ctx.pointName), groups: [{ name: null, indices: points.map((_, index) => index) }] };
  const labels = [...new Set(points.map((point) => point.label))];
  const groups = [...new Set(points.map((point) => point.series))];
  const indexed = new Map(points.map((point, index) => [JSON.stringify([point.label, point.series]), index]));
  const display = (label: string) => ctx.widget.group_by === 'document_date' ? formatDate(label) : label;
  return { labels: labels.map(display), groups: groups.map((name) => ({ name: name && ctx.widget.pivot_by === 'document_date' ? formatDate(name) : name, indices: labels.map((label) => indexed.get(JSON.stringify([label, name])) ?? null) })) };
}

export function indexedData(ctx: ChartContext, indices: (number | null)[], measure: number): ChartDatum[] {
  return indices.map((index) => index == null ? { value: null } : { value: ctx.values(ctx.dataset.points[index], measure), name: ctx.pointName(ctx.dataset.points[index]), pointIndex: index });
}

export function regionName(point: StudioChartPoint) { return point.geographic_region ? provinceLabel(point.geographic_region) : 'نامشخص'; }
