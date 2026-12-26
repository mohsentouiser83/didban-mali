'use client';

import type { EChartsOption, EChartsType } from 'echarts';
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';

import type { ChartDatum, ChartModel, ChartTheme } from '@/lib/charts/studio-chart-model';
import { cn } from '@/lib/cn';

import { FormMessage } from './field';
import { ChartTrack } from './chart-track';
import { durationInMilliseconds } from './reveal';
import { SkeletonRows } from './states';

function readTheme(element: HTMLElement): ChartTheme {
  const styles = getComputedStyle(element);
  const token = (name: string) => styles.getPropertyValue(`--color-${name}`).trim();
  return {
    primary: token('chart-primary'), soft: token('primary-soft'), analytical: token('analytical'), accent: token('accent'),
    foreground: token('foreground'), muted: token('muted'), border: token('border'),
    surface: token('surface'), canvas: token('canvas'), danger: token('danger'),
    warning: token('warning'), success: token('success'), font: styles.fontFamily,
  };
}

function chartItems(option: EChartsOption) {
  const series = Array.isArray(option.series) ? option.series : [option.series];
  return series.flatMap((entry, seriesIndex) => {
    if (!entry || !('data' in entry) || !Array.isArray(entry.data)) return [];
    return entry.data.flatMap((item: unknown, dataIndex: number) => {
      if (item == null) return [];
      const datum = typeof item === 'object' && 'value' in item ? item as ChartDatum : { value: item as ChartDatum['value'] };
      return datum.value == null ? [] : [{ seriesIndex, dataIndex, datum }];
    });
  });
}

export function ChartSurface({ title, createModel, map = false, tall = false, compact = false, onPoint }: {
  title: string; createModel: (theme: ChartTheme) => ChartModel; map?: boolean; tall?: boolean; compact?: boolean; onPoint?: (data: ChartDatum) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const onPointRef = useRef(onPoint);
  const [selected, setSelected] = useState<number>();
  const [state, setState] = useState<{
    ready: boolean;
    hasChart: boolean;
    limitation?: string;
    track?: ChartModel['track'];
    items?: ReturnType<typeof chartItems>;
    describe?: ChartModel['describe'];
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
      setSelected(undefined);
      setState({
        ready: true, hasChart: Boolean(model.option), limitation: model.limitation, track: model.track, chart,
        items: model.option && !model.track ? chartItems(model.option) : undefined, describe: model.describe,
      });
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

  const { chart, items } = state;
  const current = selected === undefined ? undefined : items?.[selected];
  const description = current && state.describe?.(current.datum);
  function choose(index?: number) {
    if (!chart || chart.isDisposed() || !items?.length) return;
    if (current) chart.dispatchAction({ type: 'downplay', seriesIndex: current.seriesIndex, dataIndex: current.dataIndex });
    setSelected(index);
    if (index === undefined) {
      chart.dispatchAction({ type: 'hideTip' });
      return;
    }
    const { seriesIndex, dataIndex } = items[index];
    chart.dispatchAction({ type: 'highlight', seriesIndex, dataIndex });
    chart.dispatchAction({ type: 'showTip', seriesIndex, dataIndex });
  }
  function navigate(event: KeyboardEvent<HTMLDivElement>) {
    if (!items?.length) return;
    const index = selected ?? 0;
    switch (event.key) {
      case 'ArrowLeft': case 'ArrowUp': choose(Math.max(0, index - 1)); break;
      case 'ArrowRight': case 'ArrowDown': choose(Math.min(items.length - 1, index + 1)); break;
      case 'Home': choose(0); break;
      case 'End': choose(items.length - 1); break;
      case 'Escape': choose(); break;
      case 'Enter': case ' ': if (current) onPoint?.(current.datum); break;
      default: return;
    }
    event.preventDefault();
  }
  return <div className="relative min-w-0 space-y-2">
    {!state.ready ? <div className="absolute inset-x-0 top-0"><SkeletonRows rows={3} label="در حال ترسیم نمودار" /></div> : null}
    <div className="relative">
      <div ref={ref} role={items?.length ? 'group' : state.hasChart && !state.track ? 'img' : undefined}
        aria-label={state.hasChart && !state.track ? title : undefined} aria-hidden={!state.hasChart || !!state.track} dir="ltr"
        tabIndex={items?.length ? 0 : undefined} onFocus={() => choose(0)} onBlur={() => choose()} onKeyDown={navigate}
        className={cn('w-full min-w-0 rounded-control focus-visible:outline-2 focus-visible:outline-primary motion-safe:transition-opacity motion-safe:duration-(--duration-content) motion-safe:ease-(--ease-reveal)', tall ? 'h-[440px]' : compact ? 'h-[210px]' : 'h-[300px]', !state.ready && 'opacity-0 pointer-events-none', state.ready && !state.hasChart && 'hidden')} />
      <span aria-live="polite" className="sr-only">{description}</span>
      {state.chart && state.track ? <ChartTrack chart={state.chart} track={state.track} title={title} onPoint={onPoint} /> : null}
    </div>
    {state.limitation ? <FormMessage tone="warning">{state.limitation}</FormMessage> : null}
  </div>;
}
