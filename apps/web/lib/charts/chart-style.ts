import type { BarSeriesOption } from 'echarts';

import type { ChartDatum, ChartTheme } from './studio-chart-model';

const axisNumber = new Intl.NumberFormat('fa-IR', { notation: 'compact', maximumFractionDigits: 2 });
export const compactValue = (value: string | number) => axisNumber.format(Number(value));

export function palette(theme: ChartTheme) {
  return [theme.primary, theme.analytical, theme.accent, theme.success, theme.danger, theme.warning];
}

export function seriesColor(theme: ChartTheme, index: number) {
  const colors = palette(theme);
  return colors[index % colors.length];
}

export function chartText(theme: ChartTheme) {
  return { fontFamily: theme.font, color: theme.foreground, fontSize: 12 };
}

export function chartLegend(theme: ChartTheme, show: boolean) {
  return {
    show, type: 'scroll' as const, top: 0, icon: 'roundRect', itemWidth: 14, itemHeight: 8,
    textStyle: { ...chartText(theme), color: theme.muted }, pageTextStyle: { color: theme.muted },
    pageIconColor: theme.primary, pageIconInactiveColor: theme.border,
  };
}

export function chartGrid(top = 44) {
  return { top, bottom: 8, right: 12, left: 18, containLabel: true };
}

export function barSeries(theme: ChartTheme, name: string, data: ChartDatum[], color: string, horizontal = false, stack?: string): BarSeriesOption {
  const radius = (negative: boolean) => {
    if (stack) return 0;
    if (horizontal) return negative ? [6, 0, 0, 6] : [0, 6, 6, 0];
    return negative ? [0, 0, 6, 6] : [6, 6, 0, 0];
  };
  return {
    type: 'bar', name, stack, barMaxWidth: horizontal ? 24 : 34, barGap: '35%',
    data: data.map(item => ({
      ...item, itemStyle: { ...item.itemStyle, borderRadius: radius(Number(item.value) < 0) },
    })),
    itemStyle: { color },
    emphasis: { itemStyle: { borderWidth: 2, borderColor: theme.surface, shadowBlur: 0 } },
    label: {
      show: !stack, color, fontFamily: theme.font, fontSize: 12,
      position: horizontal ? 'right' : 'top',
      formatter: ({ value }) => value === 0 ? '۰' : '',
    },
  };
}
