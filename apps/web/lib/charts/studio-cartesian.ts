import type { EChartsOption, SeriesOption } from 'echarts';

import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount } from '@/lib/journal-format';

import { cartesian, categoryAxis, dateSeries, groupSeries, indexedData, rowData, valueAxis, type ChartContext, type ChartDatum, type ChartModel } from './studio-chart-model';

export function bars(ctx: ChartContext): ChartModel {
  const chart = ctx.dataset.chart;
  const horizontal = ['ranked-bar', 'grouped-bar', 'stacked-bar', 'diverging-bar'].includes(chart);
  const stacked = chart === 'stacked-bar' || chart === 'percent-stacked';
  const ranked = chart === 'ranked-bar';
  if (ranked || chart === 'diverging-bar') {
    const data = rowData(ctx).sort((a, b) => Number(b.value ?? -Infinity) - Number(a.value ?? -Infinity));
    const series: SeriesOption = { type: 'bar', name: ctx.measures[0], data: data.map((item) => ({ ...item, itemStyle: { color: Number(item.value) < 0 ? ctx.theme.danger : ctx.theme.primary } })), barMaxWidth: 22 };
    return { option: cartesian(ctx, data.map(({ name }) => name ?? ''), [series], true) };
  }
  const { labels, groups } = groupSeries(ctx);
  const entries = groups.flatMap((group) => ctx.measures.map((measure, index) => ({ name: group.name ? `${group.name} · ${measure}` : measure, data: indexedData(ctx, group.indices, index) })));
  if (chart === 'percent-stacked' && entries.some(({ data }) => data.some((item) => typeof item.value === 'number' && item.value < 0))) return { limitation: 'ترکیب درصدی به مقادیر نامنفی نیاز دارد.' };
  const totals = labels.map((_, index) => entries.every(({ data }) => data[index]?.value != null) ? entries.reduce((sum, { data }) => sum + Number(data[index].value), 0) : null);
  const series: SeriesOption[] = entries.map(({ name, data }) => ({ type: 'bar', name, stack: stacked ? 'total' : undefined, barMaxWidth: 30,
    data: chart === 'percent-stacked' ? data.map((item, index) => ({ ...item, value: totals[index] && item.value != null ? Number(item.value) / totals[index]! * 100 : null })) : data,
  }));
  const option = cartesian(ctx, labels, series, horizontal);
  if (chart === 'percent-stacked') option.yAxis = { ...valueAxis(ctx, 'درصد'), min: 0, max: 100, axisLabel: { formatter: (value: number) => `${toPersianDigits(String(value))}٪` } };
  return { option };
}

export function trends(ctx: ChartContext): ChartModel {
  const chart = ctx.dataset.chart;
  const temporal = ['line', 'stacked-area', 'small-multiples', 'range-band'].includes(chart);
  const { labels, groups } = temporal ? dateSeries(ctx) : groupSeries(ctx);
  if (!labels.length) return { limitation: 'تاریخ قابل استفاده برای نمودار وجود ندارد.' };
  if (chart === 'range-band') return rangeBand(ctx, labels, groups);
  let track: ChartModel['track'];
  const series: SeriesOption[] = groups.flatMap((group) => ctx.measures.map((measure, index) => {
    const name = group.name ? `${group.name} · ${measure}` : measure;
    const data = indexedData(ctx, group.indices, index);
    if (chart === 'line' && groups.length === 1 && ctx.measures.length === 1) {
      const points = data.map((datum, position) => {
        const point = datum.pointIndex === undefined ? undefined : ctx.dataset.points[datum.pointIndex];
        const raw = point?.values_irr[ctx.dataset.measures[index].key];
        const amount = raw == null ? 'ناموجود' : `${formatJournalAmount(raw, ctx.dataset.basis.display_unit)} ${ctx.unit}`;
        return { datum, label: `${labels[position]}، ${amount}` };
      });
      track = { name: `${name} · ${ctx.unit}`, points };
    }
    if (chart === 'combo' && index === 0) return { type: 'bar', name, data, barMaxWidth: 30 };
    return { type: 'line', name, data, showSymbol: true, symbolSize: 6, connectNulls: false, lineStyle: { width: 2 },
      ...(chart === 'line' ? { smooth: 0.3, smoothMonotone: 'x', emphasis: { scale: false } } : {}),
      ...(chart === 'stacked-area' ? { stack: 'total', areaStyle: { opacity: 0.18 } } : {}) };
  }));
  if (chart === 'small-multiples') {
    const panels = series.length;
    // Each series keeps the same vertical scale and independent date axis.
    const allValues = ctx.dataset.points.flatMap((point) => ctx.measures.flatMap((_, index) => ctx.values(point, index) ?? []));
    const min = Math.min(0, ...allValues), max = Math.max(0, ...allValues);
    const height = 88 / Math.max(1, panels);
    return { option: {
      grid: series.map((_, index) => ({ left: 10, right: 12, top: `${8 + height * index}%`, height: `${height * 0.78}%`, containLabel: true })),
      xAxis: series.map((_, index) => ({ ...categoryAxis(ctx, labels), gridIndex: index, axisLabel: { show: index === panels - 1, color: ctx.theme.muted, hideOverlap: true } })),
      yAxis: series.map((_, index) => ({ ...valueAxis(ctx), gridIndex: index, min, max: max === min ? max + 1 : max, splitNumber: 2 })),
      series: series.map((item, index) => ({ ...item, xAxisIndex: index, yAxisIndex: index })),
    } };
  }
  const option = cartesian(ctx, labels, series);
  if (track) {
    // The accessible tracking label includes the unit in the space above the plot.
    option.yAxis = valueAxis(ctx);
    option.legend = { show: false };
    option.tooltip = { show: false };
  }
  return { option, track };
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
    series.push({ type: 'line', name, data: band, stack: `band-${groupIndex}`, stackStrategy: 'all', lineStyle: { width: 1.5 }, areaStyle: { opacity: 0.2 }, showSymbol: true, symbolSize: 5, connectNulls: false });
    if (ctx.measures.length > 2) {
      const base = group.name ? `${group.name} · ${ctx.measures[2]}` : ctx.measures[2];
      legend.push(base);
      series.push({ type: 'line', name: base, data: indexedData(ctx, group.indices, 2), showSymbol: true, symbolSize: 5, connectNulls: false });
    }
  }
  return { option: { ...cartesian(ctx, labels, series), legend: { data: legend, type: 'scroll', top: 4, textStyle: { color: ctx.theme.muted } } } };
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
    xAxis: valueAxis(ctx, ctx.measures[0]), yAxis: valueAxis(ctx, ctx.measures[1]),
    series: [{ type: 'scatter', name: ctx.dataset.title, data, symbolSize: bubble ? (value) => Math.max(5, 42 * Math.sqrt(Number((value as number[])[2]) / max)) : 10, itemStyle: { opacity: 0.75 } }],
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
  return { option: { xAxis: categoryAxis(ctx, items.map((item) => item.name ?? '')), yAxis: [valueAxis(ctx, ctx.unit), { type: 'value', min: 0, max: 100, axisLabel: { formatter: (value: number) => `${toPersianDigits(String(value))}٪` }, splitLine: { show: false } }],
    series: [{ type: 'bar', name: ctx.measures[0], data: items, barMaxWidth: 30 }, { type: 'line', name: 'سهم تجمعی', data: accumulated, yAxisIndex: 1, symbolSize: 6 }] } };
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
  const series: SeriesOption[] = [...ranks].map(([name, values]) => ({ type: 'line', name, data: dates.map((date) => values.get(date) ?? { value: null }), showSymbol: true, symbolSize: 7, connectNulls: false }));
  const option: EChartsOption = cartesian(ctx, dates.map(formatDate), series);
  option.yAxis = { ...valueAxis(ctx, 'رتبه'), inverse: true, min: 1, minInterval: 1, axisLabel: { formatter: (value: number) => toPersianDigits(String(value)) } };
  return { option };
}
