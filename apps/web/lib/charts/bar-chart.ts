import type { DisplayUnit } from '@/lib/api/company';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';

import { barSeries, chartGrid, chartLegend, chartText, compactValue } from './chart-style';
import { categoryAxis, valueAxis, type ChartDatum, type ChartModel, type ChartPoint, type ChartSeries, type ChartTheme } from './studio-chart-model';

export function barPoint(caption: string, raw: string | null, unit: DisplayUnit, datum: ChartDatum): ChartPoint {
  const amount = raw == null ? 'ناموجود' : formatJournalAmount(raw, unit);
  return {
    datum, detail: { caption, amount, unit: raw == null ? undefined : unitLabel[unit] },
    label: `${caption}، ${amount}${raw == null ? '' : ` ${unitLabel[unit]}`}`,
  };
}

export function barChart(theme: ChartTheme, labels: string[], series: ChartSeries[], options: {
  horizontal?: boolean; stack?: boolean; percent?: boolean; legend?: boolean;
} = {}): ChartModel {
  const { horizontal, stack, percent, legend = series.length > 1 } = options;
  const category = categoryAxis({ theme }, labels);
  const axis = { ...valueAxis({ theme, format: compactValue }), splitNumber: horizontal ? 2 : 3 };
  const hasValues = series.some(entry => entry.points.some(({ datum }) => datum.value != null && datum.value !== 0));
  const numeric = percent ? {
    ...axis, min: 0, max: 100, axisLabel: { ...axis.axisLabel, formatter: (value: number) => `${compactValue(value)}٪` },
  } : { ...axis, show: hasValues };
  const guideIndex = labels.findIndex((_, index) => series.some(entry => entry.points[index].datum.value != null));
  return {
    track: { series, guideIndex: Math.max(0, guideIndex), bars: true, horizontal, legend },
    option: {
      grid: chartGrid(legend ? 112 : series.length > 1 ? 80 : 56),
      textStyle: chartText(theme), legend: chartLegend(theme, legend), tooltip: { show: false },
      xAxis: horizontal ? numeric : category,
      yAxis: horizontal ? { ...category, inverse: true, position: 'right' } : { ...numeric, position: 'right' },
      series: series.map(entry => barSeries(theme, entry.name, entry.points.map(point => point.datum), entry.color, horizontal, stack ? 'total' : undefined)),
    },
  };
}
