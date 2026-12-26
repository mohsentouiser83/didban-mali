import type { EChartsType } from 'echarts';
import { useLayoutEffect, useRef, useState, type PointerEvent } from 'react';

import type { ChartDatum, ChartModel } from '@/lib/charts/studio-chart-model';

/** Follow the chart's actual category coordinates, including gaps and single points. */
export function ChartTrack({ chart, track, title, onPoint }: {
  chart: EChartsType;
  track: NonNullable<ChartModel['track']>;
  title: string;
  onPoint?: (point: ChartDatum) => void;
}) {
  const { series, bars, horizontal } = track;
  const [index, setIndex] = useState(track.guideIndex);
  const [lineName, setLineName] = useState<string>();
  const [legend, setLegend] = useState<Record<string, boolean>>({});
  const available = series.filter(entry => legend[entry.name] !== false);
  const multiple = series.length > 1;
  const active = available.find(entry => entry.name === lineName)
    ?? available.find(entry => entry.points[index]?.datum.value != null)
    ?? available[0];
  const points = active?.points ?? [];
  const gesture = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const marker = useRef<HTMLSpanElement>(null);
  const guide = useRef<HTMLSpanElement>(null);
  const label = useRef<HTMLSpanElement>(null);
  const selected = Math.min(index, points.length - 1);
  const current = points[selected];
  const value = current?.datum.value;
  const seriesIndex = series.indexOf(active);
  const legendSpace = track.legend ?? multiple;

  useLayoutEffect(() => {
    if (!multiple) return;
    const change = (event: unknown) => setLegend((event as { selected: Record<string, boolean> }).selected);
    chart.on('legendselectchanged', change);
    return () => { chart.off('legendselectchanged', change); };
  }, [chart, multiple]);

  useLayoutEffect(() => {
    if (!bars || !multiple) return;
    const select = (event: unknown) => {
      const { seriesIndex, dataIndex } = event as { seriesIndex: number; dataIndex: number };
      if (!series[seriesIndex]?.points[dataIndex]) return;
      setLineName(series[seriesIndex].name);
      setIndex(dataIndex);
    };
    chart.on('mouseover', select);
    return () => { chart.off('mouseover', select); };
  }, [chart, bars, multiple, series]);

  useLayoutEffect(() => {
    if (!bars || seriesIndex < 0 || value == null || chart.isDisposed()) return;
    const target = { seriesIndex, dataIndex: selected };
    chart.dispatchAction({ type: 'highlight', ...target });
    return () => {
      if (!chart.isDisposed()) chart.dispatchAction({ type: 'downplay', ...target });
    };
  }, [chart, bars, seriesIndex, selected, value]);

  useLayoutEffect(() => {
    const bubble = label.current;
    const container = bubble?.parentElement;
    if (!bubble || !container) return;
    const place = () => {
      if (chart.isDisposed()) return;
      const position = chart.convertToPixel(horizontal ? { yAxisIndex: 0 } : { xAxisIndex: 0 }, selected);
      const x = horizontal ? container.clientWidth / 2 : position;
      const left = Math.max(0, Math.min(container.clientWidth - bubble.offsetWidth, x - bubble.offsetWidth / 2));
      bubble.style.translate = `${left}px 0`;
      if (guide.current && horizontal) {
        const start = chart.convertToPixel({ xAxisIndex: 0 }, 0);
        const end = typeof value === 'number' ? chart.convertToPixel({ xAxisIndex: 0 }, value) : start;
        guide.current.style.width = `${Math.abs(end - start)}px`;
        guide.current.style.translate = `${Math.min(start, end)}px ${position - container.offsetTop}px`;
      } else if (guide.current) {
        guide.current.style.top = `${bubble.offsetTop + bubble.offsetHeight}px`;
        guide.current.style.translate = `${x}px 0`;
      }
      const dot = marker.current;
      if (!dot || typeof value !== 'number') return;
      const coordinate = chart.convertToPixel(horizontal ? { xAxisIndex: 0 } : { yAxisIndex: 0 }, value);
      dot.style.translate = horizontal
        ? `${coordinate}px ${position - container.offsetTop}px`
        : `${x}px ${coordinate - container.offsetTop}px`;
    };
    place();
    const observer = new ResizeObserver(place);
    observer.observe(container);
    observer.observe(bubble);
    chart.on('finished', place);
    return () => {
      observer.disconnect();
      chart.off('finished', place);
    };
  }, [chart, selected, current?.label, value, horizontal]);

  if (!current) return null;
  const description = multiple ? `${active.name}، ${current.label}` : current.label;

  function pointAt(event: PointerEvent<HTMLInputElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top + event.currentTarget.parentElement!.offsetTop;
    if (chart.isDisposed() || !chart.containPixel({ gridIndex: 0 }, [x, y])) return;
    const position = chart.convertFromPixel(horizontal ? { yAxisIndex: 0 } : { xAxisIndex: 0 }, horizontal ? y : x);
    if (!Number.isFinite(position)) return;
    const next = Math.max(0, Math.min(points.length - 1, Math.round(position)));
    setIndex(next);
    if (multiple && !bars) {
      let closest = active;
      let distance = Infinity;
      for (const line of available) {
        const amount = line.points[next].datum.value;
        if (typeof amount !== 'number') continue;
        const delta = Math.abs(chart.convertToPixel({ yAxisIndex: 0 }, amount) - y);
        if (delta < distance) {
          distance = delta;
          closest = line;
        }
      }
      setLineName(closest.name);
      return closest.points[next].datum;
    }
    return points[next].datum;
  }

  function activate(point: ChartDatum | undefined) {
    if (point?.pointIndex !== undefined && point.value != null) onPoint?.(point);
  }

  return <div dir="ltr" className={`absolute inset-0 ${legendSpace ? 'top-8' : ''} ${bars && multiple ? 'pointer-events-none' : ''}`}>
    <input type="range" min={0} max={points.length - 1} step={1} value={selected}
      aria-label={multiple ? `${title}، چپ و راست برای ${bars ? 'دسته' : 'روز'}، بالا و پایین برای سری` : title} aria-valuetext={description}
      className="peer absolute inset-0 m-0 size-full cursor-crosshair touch-pan-y opacity-0"
      onChange={event => setIndex(event.currentTarget.valueAsNumber)}
      onKeyDown={event => {
        if (multiple && (event.key === 'ArrowUp' || event.key === 'ArrowDown')) {
          event.preventDefault();
          const direction = event.key === 'ArrowUp' ? -1 : 1;
          setLineName(available[(available.indexOf(active) + direction + available.length) % available.length].name);
        }
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          activate(current.datum);
        }
      }}
      onPointerDown={event => {
        if (!event.isPrimary || event.button !== 0) return;
        event.preventDefault();
        event.currentTarget.focus({ preventScroll: true });
        event.currentTarget.setPointerCapture(event.pointerId);
        gesture.current = { x: event.clientX, y: event.clientY, moved: false };
        pointAt(event);
      }}
      onPointerMove={event => {
        const start = gesture.current;
        if (!event.isPrimary || (!start && event.pointerType !== 'mouse')) return;
        if (start && Math.hypot(event.clientX - start.x, event.clientY - start.y) > 5) start.moved = true;
        pointAt(event);
      }}
      onPointerUp={event => {
        if (!event.isPrimary || !gesture.current) return;
        const point = pointAt(event);
        const start = gesture.current;
        if (!start.moved && Math.hypot(event.clientX - start.x, event.clientY - start.y) <= 5) activate(point);
        gesture.current = null;
      }}
      onPointerCancel={() => { gesture.current = null; }}
      onLostPointerCapture={() => { gesture.current = null; }}
      onClick={event => event.preventDefault()}
    />
    <div aria-hidden className="pointer-events-none absolute inset-0 rounded-control peer-focus-visible:outline-2 peer-focus-visible:outline-primary" />
    <span ref={guide} aria-hidden
      className={`pointer-events-none absolute left-0 border-dashed border-primary/50 motion-safe:transition-[translate] motion-control ${horizontal ? 'top-0 border-t' : 'bottom-9 border-l'}`} />
    <span ref={label} dir="rtl" aria-hidden
      className="pointer-events-none absolute left-0 top-1 max-w-full rounded-control bg-primary-soft px-3 py-1 text-center text-xs font-medium text-foreground motion-safe:transition-[translate] motion-control">
      {multiple && <span className="block truncate pt-1 font-semibold text-foreground">{active.name}</span>}
      <span className="flex flex-wrap items-center justify-center gap-x-2 py-1">
        {current.detail.caption}
        <span className="inline-flex items-baseline gap-1">
          <bdi className="text-sm font-semibold tabular-nums text-primary">{current.detail.amount}</bdi>
          {current.detail.unit && <span className="text-muted">{current.detail.unit}</span>}
        </span>
      </span>
    </span>
    {(!bars || !multiple) && typeof value === 'number' && <span ref={marker} aria-hidden
      style={{ backgroundColor: current.datum.itemStyle?.color ?? active.color }}
      className="pointer-events-none absolute top-0 left-0 -ms-2 -mt-2 size-4 rounded-full border-[3px] border-surface ring-4 ring-primary/15 motion-safe:transition-[translate] motion-control" />}
  </div>;
}
