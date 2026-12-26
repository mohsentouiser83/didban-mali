'use client';

import type { EChartsOption, EChartsType } from 'echarts';
import { useEffect, useRef, useState } from 'react';

import type { ChartDatum, ChartModel, ChartTheme } from '@/lib/charts/studio-chart-model';
import { cn } from '@/lib/cn';

import { FormMessage } from './field';
import { ChartTrack } from './chart-track';
import { SkeletonRows } from './states';

function readTheme(element: HTMLElement): ChartTheme {
  const styles = getComputedStyle(element);
  const token = (name: string) => styles.getPropertyValue(`--color-${name}`).trim();
  return {
    primary: token('chart-primary'), analytical: token('analytical'), accent: token('accent'),
    foreground: token('foreground'), muted: token('muted'), border: token('border'),
    surface: token('surface'), canvas: token('canvas'), danger: token('danger'),
    warning: token('warning'), success: token('success'), font: styles.fontFamily,
  };
}

function durationInMilliseconds(styles: CSSStyleDeclaration, token: string): number {
  const value = styles.getPropertyValue(token).trim();
  return Number.parseFloat(value) * (value.endsWith('ms') ? 1 : 1000);
}

export function ChartSurface({ title, createModel, map = false, tall = false, onPoint }: {
  title: string; createModel: (theme: ChartTheme) => ChartModel; map?: boolean; tall?: boolean; onPoint?: (data: ChartDatum) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const onPointRef = useRef(onPoint);
  const [state, setState] = useState<{
    ready: boolean;
    hasChart: boolean;
    limitation?: string;
    track?: ChartModel['track'];
    chart?: EChartsType;
  }>({ ready: false, hasChart: false });
  useEffect(() => { onPointRef.current = onPoint; }, [onPoint]);

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    let disposed = false;
    let chart: EChartsType | undefined;
    let observer: ResizeObserver | undefined;
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
    const redraw = () => {
      if (disposed || !chart) return;
      const model = createModel(readTheme(node));
      if (model.option) {
        const styles = getComputedStyle(node);
        chart.setOption({
          ...model.option,
          animation: !preference.matches,
          animationDuration: durationInMilliseconds(styles, '--duration-page'),
          animationDurationUpdate: durationInMilliseconds(styles, '--duration-content'),
          animationEasing: 'cubicOut',
          animationEasingUpdate: 'cubicOut',
        } as EChartsOption, { notMerge: true });
      }
      setState({ ready: true, hasChart: Boolean(model.option), limitation: model.limitation, track: model.track, chart });
    };
    const controller = new AbortController();
    async function initialize() {
      try {
        const echarts = await import('echarts');
        if (map && !echarts.getMap('iran-provinces')) {
          const response = await fetch('/maps/iran-provinces.geojson', { signal: controller.signal });
          if (!response.ok) throw new Error('Map unavailable');
          const geography = await response.json();
          echarts.registerMap('iran-provinces', geography);
        }
        if (disposed || !node) return;
        chart = echarts.init(node, undefined, { renderer: 'svg' });
        chart.on('click', (params) => { if (params.data && typeof params.data === 'object') onPointRef.current?.(params.data as ChartDatum); });
        observer = new ResizeObserver(() => chart?.resize());
        observer.observe(node);
        preference.addEventListener('change', redraw);
        redraw();
      } catch {
        if (!disposed) setState({ ready: true, hasChart: false, limitation: 'نمایش نمودار امکان‌پذیر نیست. داده‌های دقیق در جدول در دسترس‌اند.' });
      }
    }
    void initialize();
    return () => {
      disposed = true;
      controller.abort();
      preference.removeEventListener('change', redraw);
      observer?.disconnect();
      chart?.dispose();
    };
  }, [createModel, map]);

  return <div className="relative min-w-0 space-y-2">
    {!state.ready ? <div className="absolute inset-x-0 top-0"><SkeletonRows rows={3} label="در حال ترسیم نمودار" /></div> : null}
    <div className="relative">
      <div ref={ref} role={state.hasChart && !state.track ? 'img' : undefined} aria-label={state.hasChart && !state.track ? title : undefined} aria-hidden={!state.hasChart || !!state.track} dir="ltr"
        className={cn('w-full min-w-0 motion-safe:transition-opacity motion-safe:duration-(--duration-content) motion-safe:ease-(--ease-reveal)', tall ? 'h-[440px]' : 'h-[300px]', !state.ready && 'opacity-0 pointer-events-none', state.ready && !state.hasChart && 'hidden')} />
      {state.chart && state.track?.points.length ? <ChartTrack chart={state.chart} track={state.track} title={title} onPoint={onPoint} /> : null}
    </div>
    {state.limitation ? <FormMessage tone="warning">{state.limitation}</FormMessage> : null}
  </div>;
}
