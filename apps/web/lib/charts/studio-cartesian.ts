import type { EChartsOption, SeriesOption } from 'echarts';

import { toPersianDigits } from '@/lib/format';

import { barChart, barPoint } from './bar-chart';
import { barSeries, chartLegend, seriesColor } from './chart-style';
import { amountPoint, dateLabels, lineAxes, lineChart, lineSeries } from './line-chart';
import { cartesian, categoryAxis, dateSeries, groupSeries, indexedData, rowData, valueAxis, type ChartContext, type ChartDatum, type ChartModel } from './studio-chart-model';

export function bars(ctx: ChartContext): ChartModel {
  const chart = ctx.dataset.chart;
  const horizontal = ['ranked-bar', 'grouped-bar', 'stacked-bar', 'diverging-bar'].includes(chart);
  const stacked = chart === 'stacked-bar' || chart === 'percent-stacked';
  const { theme, dataset } = ctx;
  const unit = dataset.basis.display_unit;
  if (chart === 'ranked-bar' || chart === 'diverging-bar') {
    const data = rowData(ctx).sort((a, b) => Number(b.value ?? -Infinity) - Number(a.value ?? -Infinity));
    const points = data.map(item => {
      const point = dataset.points[item.pointIndex!];
      const raw = point.values_irr[dataset.measures[0].key] ?? null;
      const color = Number(item.value) < 0 ? theme.danger : theme.primary;
      return barPoint(item.name ?? '', raw, unit, { ...item, itemStyle: { color } });
    });
    return barChart(theme, data.map(item => item.name ?? ''), [{ name: ctx.measures[0], color: theme.primary, points }], { horizontal });
  }
  const { labels, groups } = groupSeries(ctx);
  const entries = groups.flatMap(group => ctx.measures.map((measure, index) => ({
    name: group.name ? `${group.name} · ${measure}` : measure,
    data: indexedData(ctx, group.indices, index),
    index,
  })));
  const percent = chart === 'percent-stacked';
  if (percent && entries.some(({ data }) => data.some(item => typeof item.value === 'number' && item.value < 0))) {
    return { limitation: 'ترکیب درصدی به مقادیر نامنفی نیاز دارد.' };
  }
  const totals = percent ? labels.map((_, index) => entries.every(({ data }) => data[index].value != null)
    ? entries.reduce((sum, { data }) => sum + Number(data[index].value), 0) : null) : [];
  const series = entries.map(({ name, data, index }, position) => ({
    name, color: seriesColor(theme, position),
    points: data.map((item, category) => {
      const point = item.pointIndex === undefined ? undefined : dataset.points[item.pointIndex];
      const raw = point?.values_irr[dataset.measures[index].key] ?? null;
      const value = percent ? totals[category] && item.value != null ? Number(item.value) / totals[category]! * 100 : null : item.value;
      const result = barPoint(labels[category], raw, unit, { ...item, value });
      if (percent) {
        const share = value === null ? 'ناموجود' : `${ctx.format(Number(value))}٪`;
        result.detail.caption = `${labels[category]} · ${share}`;
        result.label = `${result.label}، ${share}`;
      }
      return result;
    }),
  }));
  return barChart(theme, labels, series, { horizontal, stack: stacked, percent });
}

export function trends(ctx: ChartContext): ChartModel {
  const chart = ctx.dataset.chart;
  const { theme, dataset } = ctx;
  const temporal = chart === 'combo' ? null : dateSeries(ctx);
  const dates = temporal?.dates ?? [];
  const { labels, groups } = temporal ? { labels: dateLabels(dates), groups: temporal.groups } : groupSeries(ctx);
  if (!labels.length) return { limitation: 'تاریخ قابل استفاده برای نمودار وجود ندارد.' };
  if (chart === 'range-band') return rangeBand(ctx, labels, groups);
  const entries = groups.flatMap(group => ctx.measures.map((measure, index) => ({
    name: group.name ? `${group.name} · ${measure}` : measure,
    data: indexedData(ctx, group.indices, index),
    index,
  })));
  if (chart === 'line') {
    const lines = entries.map(({ name, data, index }) => ({
      name,
      points: data.map((datum, position) => {
        const point = datum.pointIndex === undefined ? undefined : dataset.points[datum.pointIndex];
        const raw = point?.values_irr[dataset.measures[index].key] ?? null;
        return amountPoint(dates[position], raw, dataset.basis.display_unit, datum);
      }),
    }));
    return lineChart(theme, dates, lines);
  }
  const series: SeriesOption[] = entries.map(({ name, data, index }, position) => {
    if (chart === 'combo' && index === 0) return barSeries(theme, name, data, seriesColor(theme, position));
    const line = lineSeries(theme, name, data, seriesColor(theme, position));
    return chart === 'stacked-area' ? { ...line, stack: 'total', smooth: false, areaStyle: { opacity: 0.18 } } : line;
  });
  const axes = lineAxes(theme, labels, 44);
  if (chart === 'small-multiples') {
    const panels = series.length;
    // Each series keeps the same vertical scale and independent date axis.
    const allValues = ctx.dataset.points.flatMap((point) => ctx.measures.flatMap((_, index) => ctx.values(point, index) ?? []));
    const min = Math.min(0, ...allValues), max = Math.max(0, ...allValues);
    const height = 88 / Math.max(1, panels);
    return { option: {
      grid: series.map((_, index) => ({ left: 10, right: 12, top: `${8 + height * index}%`, height: `${height * 0.78}%`, containLabel: true })),
      xAxis: series.map((_, index) => ({ ...axes.xAxis, gridIndex: index, axisLabel: { show: index === panels - 1, color: ctx.theme.muted, hideOverlap: true } })),
      yAxis: series.map((_, index) => ({ ...axes.yAxis, gridIndex: index, min, max: max === min ? max + 1 : max, splitNumber: 2 })),
      series: series.map((item, index) => ({ ...item, xAxisIndex: index, yAxisIndex: index })),
    } };
  }
  if (chart === 'combo') {
    return { option: { ...cartesian(ctx, labels, series), yAxis: axes.yAxis } };
  }
  return { option: { ...axes, series } };
}

function rangeBand(ctx: ChartContext, labels: string[], groups: { name: string | null; indices: (number | null)[] }[]): ChartModel {
  const series: SeriesOption[] = [];
  const legend: string[] = [];
  for (const [groupIndex, group] of groups.entries()) {
    const lower: ChartDatum[] = [], band: ChartDatum[] = [];
    for (const index of group.indices) {
      const point = index == null ? null : ctx.dataset.points[index];
      const a = point ? ctx.values(point, 0) : null, b = point ? ctx.values(point, 1) : null;
      if (a == null || b == null) { lower.push({ value: null }); band.push({ value: null }); continue; }
      lower.push({ value: Math.min(a, b), pointIndex: index! });
      band.push({ value: Math.abs(b - a), pointIndex: index! });
    }
    const name = group.name ?? `${ctx.measures[0]} تا ${ctx.measures[1]}`;
    series.push({ type: 'line', name: `${name} · حد پایین`, data: lower, stack: `band-${groupIndex}`, stackStrategy: 'all', lineStyle: { opacity: 0 }, itemStyle: { opacity: 0 }, symbol: 'none' });
    legend.push(name);
    const color = seriesColor(ctx.theme, legend.length - 1);
    series.push({
      ...lineSeries(ctx.theme, name, band, color, false), stack: `band-${groupIndex}`, stackStrategy: 'all',
      smooth: false, areaStyle: { opacity: 0.2, color },
    });
    if (ctx.measures.length > 2) {
      const base = group.name ? `${group.name} · ${ctx.measures[2]}` : ctx.measures[2];
      legend.push(base);
      series.push(lineSeries(ctx.theme, base, indexedData(ctx, group.indices, 2), seriesColor(ctx.theme, legend.length - 1), false));
    }
  }
  return { option: { ...lineAxes(ctx.theme, labels, 44), series, legend: { ...chartLegend(ctx.theme, true), data: legend } } };
}

export function pointPlot(ctx: ChartContext): ChartModel {
  const bubble = ctx.dataset.chart === 'bubble';
  const data = ctx.dataset.points.flatMap((point, index) => {
    const x = ctx.values(point, 0), y = ctx.values(point, 1), size = bubble ? ctx.values(point, 2) : 1;
    return x == null || y == null || size == null || size < 0 ? [] : [{ name: ctx.pointName(point), value: [x, y, size], pointIndex: index }];
  });
  if (!data.length) return { limitation: 'مقادیر لازم برای محور‌های نمودار وجود ندارد.' };
  const max = data.reduce((largest, item) => Math.max(largest, item.value[2]), 1);
  return { limitation: data.length !== ctx.dataset.points.length ? 'ردیف‌های فاقد مقادیر محور‌ها یا اندازهٔ نامعتبر نمایش داده نشده‌اند.' : undefined, option: {
    xAxis: valueAxis(ctx, ctx.measures[0]), yAxis: { ...valueAxis(ctx, ctx.measures[1]), position: 'right' },
    series: [{ type: 'scatter', name: ctx.dataset.title, data, symbolSize: bubble ? (value) => Math.max(5, 42 * Math.sqrt(Number((value as number[])[2]) / max)) : 10, itemStyle: { color: ctx.theme.primary, borderColor: ctx.theme.surface, borderWidth: 2, opacity: 0.85 }, emphasis: { scale: false, itemStyle: { borderWidth: 3, borderColor: ctx.theme.soft } } }],
  } };
}

export function pareto(ctx: ChartContext): ChartModel {
  const items = rowData(ctx).filter((item) => item.value !== null).sort((a, b) => Number(b.value) - Number(a.value));
  if (items.some((item) => Number(item.value) < 0)) return { limitation: 'نمودار پارتو به مقادیر نامنفی نیاز دارد.' };
  if (items.length !== ctx.dataset.points.length) return { limitation: 'سهم تجمعی با مقادیر ناموجود قابل محاسبه نیست.' };
  const total = items.reduce((sum, item) => sum + Number(item.value), 0);
  if (!total) return { limitation: 'سهم تجمعی برای مجموع صفر تعریف نشده است.' };
  let running = 0;
  const accumulated = items.map((item) => ({ value: (running += Number(item.value)) / total * 100, pointIndex: item.pointIndex }));
  const { yAxis } = lineAxes(ctx.theme, []);
  return { option: { xAxis: categoryAxis(ctx, items.map((item) => item.name ?? '')), yAxis: [{ ...yAxis, name: ctx.unit, position: 'left', scale: false }, { type: 'value', min: 0, max: 100, axisLabel: { formatter: (value: number) => `${toPersianDigits(String(value))}٪` }, splitLine: { show: false } }],
    series: [barSeries(ctx.theme, ctx.measures[0], items, ctx.theme.primary), { ...lineSeries(ctx.theme, 'سهم تجمعی', accumulated, ctx.theme.analytical, false), yAxisIndex: 1 }] } };
}

export function bump(ctx: ChartContext): ChartModel {
  const dateMap = new Map<string, { index: number; entity: string; value: number }[]>();
  ctx.dataset.points.forEach((point, index) => {
    const value = ctx.values(point);
    if (!point.document_date || value == null) return;
    const entity = ctx.widget.group_by === 'document_date' ? point.series : point.label;
    if (!entity) return;
    const rows = dateMap.get(point.document_date) ?? [];
    rows.push({ index, entity, value }); dateMap.set(point.document_date, rows);
  });
  const dates = [...dateMap.keys()].sort();
  const ranks = new Map<string, Map<string, ChartDatum>>();
  dates.forEach((date) => {
    const rows = dateMap.get(date)!.sort((a, b) => b.value - a.value);
    let rank = 1;
    rows.forEach((row, index) => {
      if (index && row.value < rows[index - 1].value) rank = index + 1;
      const values = ranks.get(row.entity) ?? new Map<string, ChartDatum>();
      values.set(date, { value: rank, pointIndex: row.index }); ranks.set(row.entity, values);
    });
  });
  if (!ranks.size) return { limitation: 'دادهٔ رتبه‌بندی در تاریخ‌های انتخاب‌شده وجود ندارد.' };
  const series = [...ranks].map(([name, values], index) => {
    const data = dates.map(date => values.get(date) ?? { value: null });
    return { ...lineSeries(ctx.theme, name, data, seriesColor(ctx.theme, index), false), smooth: false, symbolSize: 7 };
  });
  const axes = lineAxes(ctx.theme, dateLabels(dates), 44);
  const option: EChartsOption = { ...axes, series };
  option.yAxis = { ...axes.yAxis, name: 'رتبه', inverse: true, min: 1, minInterval: 1, axisLabel: { formatter: (value: number) => toPersianDigits(String(value)) } };
  return { option };
}
