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
  const { name, points } = track;
  const [index, setIndex] = useState(0);
  const [visible, setVisible] = useState(false);
  const gesture = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const marker = useRef<HTMLSpanElement>(null);
  const label = useRef<HTMLSpanElement>(null);
  const selected = Math.min(index, points.length - 1);
  const current = points[selected];
  const value = current.datum.value;

  useLayoutEffect(() => {
    const bubble = label.current;
    if (!bubble || !visible) return;
    const place = () => {
      if (chart.isDisposed()) return;
      const x = chart.convertToPixel({ xAxisIndex: 0 }, selected);
      const left = Math.max(0, Math.min(chart.getWidth() - bubble.offsetWidth, x - bubble.offsetWidth / 2));
      bubble.style.translate = `${left}px 0`;
      const dot = marker.current;
      if (!dot || typeof value !== 'number') return;
      const y = chart.convertToPixel({ yAxisIndex: 0 }, value);
      dot.style.translate = `${x}px ${y}px`;
    };
    place();
    chart.on('finished', place);
    return () => { chart.off('finished', place); };
  }, [chart, selected, current.label, value, visible]);

  function pointAt(event: PointerEvent<HTMLInputElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    if (chart.isDisposed() || !chart.containPixel({ gridIndex: 0 }, [x, y])) return;
    const position = chart.convertFromPixel({ xAxisIndex: 0 }, x);
    if (!Number.isFinite(position)) return;
    const next = Math.max(0, Math.min(points.length - 1, Math.round(position)));
    setIndex(next);
    setVisible(true);
    return points[next].datum;
  }

  function activate(point: ChartDatum | undefined) {
    if (point?.pointIndex !== undefined && point.value != null) onPoint?.(point);
  }

  return <div dir="ltr" className="absolute inset-0">
    <input type="range" min={0} max={points.length - 1} step={1} value={selected}
      aria-label={title} aria-valuetext={current.label}
      className="peer absolute inset-0 m-0 size-full cursor-crosshair touch-pan-y opacity-0"
      onFocus={() => setVisible(true)} onBlur={() => setVisible(false)}
      onChange={event => { setIndex(event.currentTarget.valueAsNumber); setVisible(true); }}
      onKeyDown={event => {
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
      onPointerCancel={() => { gesture.current = null; setVisible(false); }}
      onLostPointerCapture={() => { gesture.current = null; }}
      onPointerLeave={event => {
        if (!gesture.current && event.pointerType === 'mouse' && !event.currentTarget.matches(':focus-visible')) setVisible(false);
      }}
      onClick={event => event.preventDefault()}
    />
    <div aria-hidden className="pointer-events-none absolute inset-0 rounded-control peer-focus-visible:outline-2 peer-focus-visible:outline-primary" />
    {!visible && <span dir="rtl" aria-hidden className="pointer-events-none absolute inset-x-0 top-1 truncate text-center text-xs text-muted">{name}</span>}
    {visible && <span ref={label} dir="rtl" aria-hidden className="pointer-events-none absolute left-0 top-1 max-w-full rounded-control bg-primary-soft px-3 py-1 text-center text-xs font-medium text-foreground motion-safe:transition-[translate] motion-control">
      {current.label}
    </span>}
    {visible && typeof value === 'number' && <span ref={marker} aria-hidden
      className="pointer-events-none absolute top-0 left-0 -ms-1.5 -mt-1.5 size-3 rounded-full border-2 border-surface bg-chart-primary motion-safe:transition-[translate] motion-control" />}
  </div>;
}
