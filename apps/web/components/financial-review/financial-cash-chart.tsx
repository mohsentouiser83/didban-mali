'use client';

import { useCallback } from 'react';
import { ChartSurface } from '@/components/ui/chart-surface';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import type { Forecast } from '@/lib/api/liquidity';
import type { ChartTheme, ChartModel } from '@/lib/charts/studio-chart-model';
import { amount } from '@/lib/financial-review-format';
import { formatDate } from '@/lib/format';

export function FinancialCashChart({ forecast }: { forecast: Forecast }) {
  const createModel = useCallback((theme: ChartTheme): ChartModel => {
    const projections = [{ name: 'مبنا', projection: forecast.baseline }, ...forecast.scenarios];
    const days = forecast.baseline.days;
    const series = projections.map(({ name, projection }, index) => {
      const byDay = new Map(projection.days.map(day => [day.day, day.closing_irr]));
      const values = days.map(day => {
        const value = byDay.get(day.day);
        return value == null ? null : Number(value);
      });
      return { name, type: 'line' as const, data: values, connectNulls: false, showSymbol: values.filter(value => value != null).length <= 1, lineStyle: { color: index ? theme.analytical : theme.primary }, itemStyle: { color: index ? theme.analytical : theme.primary } };
    });
    if (!series.some(row => row.data.some(value => value != null))) return { limitation: 'ماندهٔ پایان روز در این مبنا قابل احراز نیست. جریان‌های معلوم در جدول آمده‌اند.' };
    if (forecast.floor.floor_irr !== null) series.push({ name: 'حداقل عملیاتی', type: 'line', data: days.map(() => Number(forecast.floor.floor_irr)), connectNulls: false, showSymbol: false, lineStyle: { color: theme.warning }, itemStyle: { color: theme.warning } });
    return { option: {
      animation: !theme.reducedMotion, textStyle: { fontFamily: theme.font, color: theme.foreground }, legend: { top: 0, textStyle: { color: theme.muted } },
      grid: { left: 12, right: 12, top: 40, bottom: 24, containLabel: true },
      xAxis: { type: 'category', data: days.map(day => formatDate(day.day)), axisLabel: { color: theme.muted, hideOverlap: true }, axisLine: { lineStyle: { color: theme.border } } },
      yAxis: { type: 'value', name: 'ریال', axisLabel: { formatter: (value: number) => value.toLocaleString('fa-IR', { notation: 'compact' }), color: theme.muted }, splitLine: { lineStyle: { color: theme.border } } },
      tooltip: { trigger: 'axis', renderMode: 'richText', confine: true, textStyle: { fontFamily: theme.font },
        formatter: (items) => {
          const points = Array.isArray(items) ? items : [items];
          return points.map(item => {
            const projection = item.seriesIndex === undefined ? undefined : projections[item.seriesIndex]?.projection;
            const value = projection?.days[item.dataIndex]?.closing_irr ?? (item.seriesName === 'حداقل عملیاتی' ? forecast.floor.floor_irr : null);
            return `${item.seriesName}: ${amount(value ?? null)}`;
          }).join('\n');
        } },
      series,
    } };
  }, [forecast]);
  return <div className="space-y-3">
    <ChartSurface title="روند ماندهٔ نقدی پیش‌بینی‌شده" createModel={createModel}/>
    <Table stickyFirstColumn caption="ماندهٔ روزانه و جریان‌های معلوم"><THead><tr><TH>روز</TH><TH>ورودی معلوم</TH><TH>خروجی معلوم</TH><TH>ماندهٔ مبنا</TH>{forecast.scenarios.map(row=><TH key={row.name}>{row.name}</TH>)}</tr></THead><tbody>{forecast.baseline.days.map(day=><TR key={day.day}><TD>{formatDate(day.day)}</TD><TD>{amount(day.known_inflow_irr)}</TD><TD>{amount(day.known_outflow_irr)}</TD><TD>{amount(day.closing_irr)}</TD>{forecast.scenarios.map(row=><TD key={row.name}>{amount(row.projection.days.find(candidate=>candidate.day===day.day)?.closing_irr??null)}</TD>)}</TR>)}</tbody></Table>
  </div>;
}
