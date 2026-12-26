import type { CustomSeriesRenderItem, EChartsOption, SeriesOption } from 'echarts';

import { formatDate } from '@/lib/format';
import { provinceLabel } from '@/lib/report-widget-catalog';
import { barSeries, chartLegend, seriesColor } from './chart-style';

import { cartesian, categoryAxis, rowData, valueAxis, type ChartContext, type ChartModel } from './studio-chart-model';

export function waterfall(ctx: ChartContext): ChartModel {
  const data = rowData(ctx);
  let cumulative: number | null = 0;
  const values = data.map((item, index) => {
    const from = cumulative;
    cumulative = from == null || item.value == null ? null : from + Number(item.value);
    return { name: item.name, value: [index, from, cumulative], pointIndex: item.pointIndex };
  });
  const renderItem: CustomSeriesRenderItem = (_params, api) => {
    if (api.value(1) == null || api.value(2) == null || !Number.isFinite(Number(api.value(1))) || !Number.isFinite(Number(api.value(2)))) return;
    const start = api.coord([api.value(0), api.value(1)]), end = api.coord([api.value(0), api.value(2)]);
    const width = Math.min(32, Math.abs((api.size?.([1, 0]) as number[] | undefined)?.[0] ?? 28) * 0.6);
    const positive = Number(api.value(2)) >= Number(api.value(1));
    return {
      type: 'rect',
      shape: { x: start[0] - width / 2, y: Math.min(start[1], end[1]), width,
        height: Math.max(1, Math.abs(start[1] - end[1])), r: positive ? [5, 5, 0, 0] : [0, 0, 5, 5] },
      style: { fill: positive ? ctx.theme.primary : ctx.theme.danger },
    };
  };
  return { option: { xAxis: categoryAxis(ctx, data.map((item) => item.name ?? '')), yAxis: { ...valueAxis(ctx, ctx.unit), position: 'right' }, series: [{ type: 'custom', name: ctx.measures[0], renderItem, dimensions: ['category', 'start', 'end'], encode: { x: 0, y: [1, 2] }, data: values }] } };
}

export function histogram(ctx: ChartContext): ChartModel {
  const values = ctx.dataset.points.flatMap((point) => ctx.values(point) ?? []);
  if (!values.length) return { limitation: 'دادهٔ عددی کافی برای توزیع وجود ندارد.' };
  const min = Math.min(...values), max = Math.max(...values);
  const count = min === max ? 1 : Math.min(20, Math.max(2, Math.ceil(Math.sqrt(values.length))));
  const width = (max - min) / count || 1;
  const bins = Array.from({ length: count }, () => 0);
  values.forEach((value) => { bins[Math.min(count - 1, Math.floor((value - min) / width))]++; });
  const labels = bins.map((_, index) => min === max ? ctx.format(min) : `${ctx.format(min + width * index)} تا ${ctx.format(min + width * (index + 1))}`);
  const series = barSeries(ctx.theme, 'تعداد', bins.map(value => ({ value })), ctx.theme.primary);
  const option = cartesian(ctx, labels, [{ ...series, barCategoryGap: 0, barMaxWidth: 80 }]);
  option.yAxis = { ...valueAxis(ctx, 'تعداد'), position: 'right', minInterval: 1 };
  return { option };
}

const quantile = (sorted: number[], fraction: number) => {
  const index = (sorted.length - 1) * fraction, lower = Math.floor(index);
  return sorted[lower] + (sorted[Math.min(lower + 1, sorted.length - 1)] - sorted[lower]) * (index - lower);
};
export function boxPlot(ctx: ChartContext): ChartModel {
  const groups = new Map<string, number[]>();
  ctx.dataset.points.forEach((point) => {
    const value = ctx.values(point);
    if (value == null) return;
    const label = ctx.widget.pivot_by ? point.label : 'همهٔ ردیف‌ها';
    const samples = groups.get(label) ?? []; samples.push(value); groups.set(label, samples);
  });
  if (!groups.size) return { limitation: 'دادهٔ عددی کافی برای توزیع وجود ندارد.' };
  const data = [...groups].map(([, values]) => { const sorted = values.sort((a, b) => a - b); return [sorted[0], quantile(sorted, .25), quantile(sorted, .5), quantile(sorted, .75), sorted.at(-1)!]; });
  return { option: cartesian(ctx, [...groups.keys()], [{
    type: 'boxplot', name: ctx.measures[0], data,
    itemStyle: { color: ctx.theme.soft, borderColor: ctx.theme.primary, borderWidth: 2 },
  }]) };
}

export function comparison(ctx: ChartContext): ChartModel {
  const data = ctx.dataset.points.flatMap((point, index) => {
    const left = ctx.values(point, 0), right = ctx.values(point, 1);
    return left == null || right == null ? [] : [{ name: ctx.pointName(point), value: [left, right, index], pointIndex: index }];
  });
  if (!data.length) return { limitation: 'هر دو مقدار مقایسه باید موجود باشند.' };
  const renderItem: CustomSeriesRenderItem = (_params, api) => {
    if (!Number.isFinite(Number(api.value(0))) || !Number.isFinite(Number(api.value(1)))) return;
    const a = api.coord([api.value(0), api.value(2)]), b = api.coord([api.value(1), api.value(2)]);
    if (ctx.dataset.chart === 'bullet') {
      const origin = api.coord([0, api.value(2)]);
      return { type: 'group', children: [
        { type: 'rect', shape: { x: Math.min(origin[0], a[0]), y: a[1] - 6, width: Math.abs(a[0] - origin[0]), height: 12, r: 5 }, style: { fill: ctx.theme.primary } },
        { type: 'line', shape: { x1: b[0], x2: b[0], y1: b[1] - 12, y2: b[1] + 12 }, style: { stroke: ctx.theme.analytical, lineWidth: 3 } },
      ] };
    }
    return { type: 'group', children: [
      { type: 'line', shape: { x1: a[0], x2: b[0], y1: a[1], y2: b[1] }, style: { stroke: ctx.theme.primary, lineWidth: 3, opacity: 0.4 } },
      { type: 'circle', shape: { cx: a[0], cy: a[1], r: 6 }, style: { fill: ctx.theme.primary, stroke: ctx.theme.surface, lineWidth: 2 } },
      { type: 'circle', shape: { cx: b[0], cy: b[1], r: 6 }, style: { fill: ctx.theme.accent, stroke: ctx.theme.surface, lineWidth: 2 } },
    ] };
  };
  return { option: { xAxis: valueAxis(ctx, ctx.unit), yAxis: { ...categoryAxis(ctx, ctx.dataset.points.map(ctx.pointName)), position: 'right', inverse: true }, series: [{ type: 'custom', name: `${ctx.measures[0]} · ${ctx.measures[1]}`, renderItem, encode: { x: [0, 1], y: 2 }, data }] } };
}

export function heatmap(ctx: ChartContext): ChartModel {
  const calendar = ctx.dataset.chart === 'calendar';
  const points = ctx.dataset.points;
  const data: { value: [number, number, number]; pointIndex: number; name: string }[] = [];
  let xs: string[], ys: string[];
  if (calendar) {
    const dates = points.flatMap((point) => point.document_date ?? []).sort();
    if (!dates.length) return { limitation: 'تاریخ قابل استفاده وجود ندارد.' };
    const first = new Date(`${dates[0]}T00:00:00Z`);
    const start = first.getTime() - ((first.getUTCDay() + 1) % 7) * 86400000;
    const days = Math.round((new Date(`${dates.at(-1)}T00:00:00Z`).getTime() - start) / 86400000);
    const weeks = Math.floor(days / 7) + 1;
    xs = Array.from({ length: weeks }, (_, index) => formatDate(new Date(start + index * 7 * 86400000).toISOString().slice(0, 10)));
    ys = ['شنبه', 'یکشنبه', 'دوشنبه', 'سه‌شنبه', 'چهارشنبه', 'پنجشنبه', 'جمعه'];
    const seen = new Set<string>();
    for (const [index, point] of points.entries()) {
      const value = ctx.values(point);
      if (!point.document_date || value == null) continue;
      if (seen.has(point.document_date)) return { limitation: 'برای یک مقدار در هر روز، داده را بر اساس تاریخ گروه‌بندی کنید.' };
      seen.add(point.document_date);
      const day = Math.round((new Date(`${point.document_date}T00:00:00Z`).getTime() - start) / 86400000);
      data.push({ value: [Math.floor(day / 7), day % 7, value], pointIndex: index, name: formatDate(point.document_date) });
    }
  } else {
    xs = [...new Set(points.map((point) => point.series ?? 'نامشخص'))];
    ys = [...new Set(points.map((point) => point.label))];
    points.forEach((point, index) => { const value = ctx.values(point); if (value != null) data.push({ value: [xs.indexOf(point.series ?? 'نامشخص'), ys.indexOf(point.label), value], pointIndex: index, name: ctx.pointName(point) }); });
  }
  if (!data.length) return { limitation: 'مقادیر قابل نمایش وجود ندارد.' };
  const values = data.map((item) => item.value[2]);
  const min = Math.min(...values), max = Math.max(...values);
  return { option: { legend: { show: false }, grid: { top: 20, bottom: 56, left: 10, right: 12, containLabel: true }, xAxis: { ...categoryAxis(ctx, xs) }, yAxis: { ...categoryAxis(ctx, ys), inverse: true, position: 'right' },
    visualMap: { min, max: max === min ? min + 1 : max, dimension: 2, calculable: true, orient: 'horizontal', left: 'center', bottom: 0, inRange: { color: [ctx.theme.soft, ctx.theme.primary, ctx.theme.analytical] }, textStyle: { color: ctx.theme.muted }, formatter: (value) => value == null ? '—' : ctx.format(typeof value === 'string' || typeof value === 'number' ? value : String(value)) },
    series: [{ type: 'heatmap', data, itemStyle: { borderWidth: 2, borderRadius: 3, borderColor: ctx.theme.surface }, emphasis: { itemStyle: { borderColor: ctx.theme.primary, borderWidth: 2 } } }] } };
}

export function timeline(ctx: ChartContext): ChartModel {
  const data = ctx.dataset.points.flatMap((point, index) => point.document_date && point.interval_end_date && point.interval_end_date >= point.document_date ? [{ name: ctx.pointName(point), value: [Date.parse(point.document_date), Date.parse(point.interval_end_date), index], pointIndex: index }] : []);
  if (!data.length) return { limitation: 'بازه‌های زمانی معتبر وجود ندارد.' };
  const renderItem: CustomSeriesRenderItem = (_params, api) => {
    const a = api.coord([api.value(0), api.value(2)]), b = api.coord([api.value(1), api.value(2)]);
    return { type: 'rect', shape: { x: a[0], y: a[1] - 6, width: Math.max(4, b[0] - a[0]), height: 12, r: 4 }, style: { fill: ctx.theme.primary } };
  };
  return { option: { xAxis: { type: 'time', splitLine: { show: true, lineStyle: { color: ctx.theme.border, type: 'dashed' } }, axisLabel: { color: ctx.theme.muted, formatter: (value: number) => formatDate(new Date(value).toISOString().slice(0, 10)), hideOverlap: true } }, yAxis: { ...categoryAxis(ctx, ctx.dataset.points.map(ctx.pointName)), position: 'right', inverse: true }, series: [{ type: 'custom', name: 'بازه زمانی', renderItem, encode: { x: [0, 1], y: 2 }, data }] } };
}

export function proportions(ctx: ChartContext): ChartModel {
  const chart = ctx.dataset.chart;
  const data = rowData(ctx).filter((item) => item.value != null);
  if (data.some((item) => Number(item.value) < 0)) return { limitation: 'این نمودار به مقادیر نامنفی نیاز دارد.' };
  if (data.length !== ctx.dataset.points.length) return { limitation: 'ترکیب و سهم با مقادیر ناموجود قابل محاسبه نیست.' };
  if (!data.some((item) => Number(item.value) > 0)) return { limitation: 'مجموع مقادیر صفر است.' };
  const positive = data.filter((item) => Number(item.value) > 0).map((item) => ({ ...item, value: Number(item.value) }));
  const itemStyle = { borderWidth: 2, borderColor: ctx.theme.surface, borderRadius: 5 };
  let series: SeriesOption;
  if (chart === 'donut') series = { type: 'pie', radius: ['48%', '72%'], center: ['50%', '55%'], data: positive, itemStyle, label: { show: false }, stillShowZeroSum: false, emphasis: { scaleSize: 4 } };
  else if (chart === 'treemap') series = { type: 'treemap', data: positive, roam: false, nodeClick: false, breadcrumb: { show: false }, label: { show: true, overflow: 'truncate', color: ctx.theme.surface }, itemStyle: { ...itemStyle, gapWidth: 2 } };
  else if (chart === 'funnel') series = { type: 'funnel', data: positive, sort: 'none', left: '10%', width: '80%', top: 42, bottom: 12, itemStyle, label: { position: 'inside', color: ctx.theme.surface, overflow: 'truncate' } };
  else {
    const children = new Map<string, typeof positive>();
    positive.forEach((item) => { const point = ctx.dataset.points[item.pointIndex!]; const group = children.get(point.label) ?? []; group.push({ ...item, name: point.series ?? 'نامشخص' }); children.set(point.label, group); });
    if (chart === 'sunburst') series = { type: 'sunburst', data: [...children].map(([name, data]) => ({ name, children: data })), radius: ['15%', '83%'], itemStyle, label: { rotate: 'radial', overflow: 'truncate', color: ctx.theme.surface } };
    else {
      const labels = new Map<string, string>();
      const links = [...children].flatMap(([group, values]) => values.map((value) => {
        const source = `source:${group}`, target = `target:${value.name}`;
        labels.set(source, group); labels.set(target, value.name ?? 'نامشخص');
        return { source, target, value: value.value, pointIndex: value.pointIndex };
      }));
      series = { type: 'sankey', data: [...labels.keys()].map((name) => ({ name })), links, orient: 'horizontal', nodeAlign: 'justify', itemStyle: { borderColor: ctx.theme.surface, borderWidth: 1 }, draggable: false, left: '12%', right: '22%', label: { formatter: (params) => labels.get(params.name) ?? params.name, width: 90, overflow: 'truncate' }, lineStyle: { color: 'gradient', opacity: .35 } };
    }
  }
  return { option: { legend: chartLegend(ctx.theme, chart === 'donut'), series: [series] } };
}

export function radar(ctx: ChartContext): ChartModel {
  const data = ctx.dataset.points.flatMap((point, index) => {
    const values = ctx.measures.map((_, measure) => ctx.values(point, measure));
    return values.some((value) => value == null) ? [] : [{ name: ctx.pointName(point), value: values as number[], pointIndex: index }];
  });
  if (ctx.measures.length < 3 || !data.length) return { limitation: 'نمودار راداری به حداقل سه مقدار قابل مقایسه نیاز دارد.' };
  const indicator = ctx.measures.map((name, index) => {
    const values = data.map((point) => point.value[index]);
    const min = Math.min(0, ...values), max = Math.max(0, ...values);
    return { name, min, max: min === max ? max + 1 : max };
  });
  return { option: {
    legend: chartLegend(ctx.theme, true),
    radar: {
      indicator, radius: '60%', axisName: { color: ctx.theme.muted },
      splitLine: { lineStyle: { color: ctx.theme.border, type: 'dashed' } },
      splitArea: { show: false }, axisLine: { lineStyle: { color: ctx.theme.border } },
    },
    series: [{
      type: 'radar', data: data.map((item, index) => {
        const color = seriesColor(ctx.theme, index);
        return { ...item, itemStyle: { color, borderColor: ctx.theme.surface, borderWidth: 2 },
          lineStyle: { color, width: 3 }, areaStyle: { color, opacity: 0.14 } };
      }), symbol: 'circle', symbolSize: 8,
    }],
  } };
}

export function mapChart(ctx: ChartContext): ChartModel {
  const groups = new Map<string, { value: number; complete: boolean; indices: number[] }>();
  ctx.dataset.points.forEach((point, index) => {
    if (!point.geographic_region) return;
    const group = groups.get(point.geographic_region) ?? { value: 0, complete: true, indices: [] };
    const value = ctx.values(point); group.indices.push(index);
    if (value == null) group.complete = false; else group.value += value;
    groups.set(point.geographic_region, group);
  });
  const data = [...groups].flatMap(([name, group]) => group.complete ? [{ name, value: group.value, pointIndex: group.indices.length === 1 ? group.indices[0] : undefined }] : []);
  if (!data.length) return { limitation: 'دادهٔ معتبر با استان مشخص وجود ندارد.' };
  const values = data.map(({ value }) => value), min = Math.min(...values), max = Math.max(...values);
  const option: EChartsOption = { legend: { show: false }, visualMap: { min, max: min === max ? max + 1 : max, left: 'center', bottom: 0, orient: 'horizontal', inRange: { color: [ctx.theme.soft, ctx.theme.primary, ctx.theme.analytical] }, textStyle: { color: ctx.theme.muted }, formatter: (value) => value == null ? '—' : ctx.format(typeof value === 'string' || typeof value === 'number' ? value : String(value)) }, series: [{ type: 'map', map: 'iran-provinces', nameProperty: 'shapeName', roam: false, data, top: 8, bottom: 58, itemStyle: { areaColor: ctx.theme.canvas, borderColor: ctx.theme.border }, emphasis: { label: { show: true, formatter: (params) => provinceLabel(params.name) }, itemStyle: { areaColor: ctx.theme.primary, borderColor: ctx.theme.surface, borderWidth: 2 } } }] };
  return { option };
}
