import { ArrowsOutLineHorizontalIcon } from '@phosphor-icons/react/dist/csr/ArrowsOutLineHorizontal';
import { DotsSixVerticalIcon } from '@phosphor-icons/react/dist/csr/DotsSixVertical';
import { useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import type { StudioWidget } from '@/lib/api/report-studio';
import { chartLabel } from '@/lib/report-widget-catalog';
import { gridColumns, layoutColumns, packWidgets, widgetGridStyle, widgetWidth, widgetWidths, widgetWidthLabels } from '@/lib/report-widget-layout';
import { cn } from '@/lib/cn';

export function StudioLayout({ widgets, active, onSelect, onChange, onUndo, canUndo }: {
  widgets: StudioWidget[]; active: number; onSelect: (index: number) => void; onChange: (widgets: StudioWidget[], active: number) => void; onUndo: () => void; canUndo: boolean;
}) {
  const board = useRef<HTMLDivElement>(null);
  const [dragged, setDragged] = useState<number>();
  const [target, setTarget] = useState<number>();
  const dragRef = useRef<{ index: number; x: number; y: number; target: number; moving: boolean } | undefined>(undefined);
  const [resize, setResize] = useState<{ index: number; width: number }>();
  const resizeRef = useRef<{ index: number; width: number; start: number; initial: number; boardWidth: number } | undefined>(undefined);
  const widths = widgets.map((widget) => widgetWidth(widget, gridColumns(widgets)));
  const display = packWidgets(widgets, resize ? widths.map((width, index) => index === resize.index ? resize.width : width) : widths);

  function move(from: number, to: number) {
    if (from === to || to < 0 || to >= widgets.length) return;
    const reordered = [...widgets], reorderedWidths = [...widths];
    reordered.splice(to, 0, ...reordered.splice(from, 1));
    reorderedWidths.splice(to, 0, ...reorderedWidths.splice(from, 1));
    onChange(packWidgets(reordered, reorderedWidths), to);
    requestAnimationFrame(() => document.getElementById(`studio-layout-move-${to}`)?.focus());
  }
  function changeWidth(index: number, width: number) {
    onChange(packWidgets(widgets, widths.map((value, candidate) => candidate === index ? width : value)), index);
  }
  return <Panel className="space-y-3" aria-label="چیدمان ویجت‌ها">
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-base font-medium">چیدمان داشبورد</h2><Button variant="secondary" disabled={!canUndo} onClick={onUndo}>بازگردانی چیدمان</Button></div>
    <div ref={board} className="grid min-w-0 grid-cols-1 sm:auto-rows-[minmax(96px,auto)] sm:[grid-template-columns:repeat(120,minmax(0,1fr))]" dir="rtl">
      {display.map((widget, index) => <div key={index} style={{ '--widget-column': widgetGridStyle(widget, layoutColumns).gridColumn, '--widget-row': widgetGridStyle(widget, layoutColumns).gridRow } as React.CSSProperties}
        className="min-w-0 p-1 sm:[grid-column:var(--widget-column)] sm:[grid-row:var(--widget-row)]" data-studio-widget-index={index}>
        <div className={cn('relative flex h-full min-h-24 flex-col gap-1 rounded-panel border bg-canvas p-2 transition-colors duration-(--duration-control)', active === index ? 'border-primary bg-primary-soft' : 'border-border', target === index && dragged !== index && 'ring-2 ring-primary')}>
          <div className="flex min-w-0 items-center gap-1">
            <Button id={`studio-layout-move-${index}`} className="shrink-0 !px-1 touch-none cursor-grab active:cursor-grabbing" variant="ghost" aria-label={`جابجایی ${widget.title}`}
              onPointerDown={(event) => { event.currentTarget.setPointerCapture(event.pointerId); dragRef.current = { index, x: event.clientX, y: event.clientY, target: index, moving: false }; }}
              onPointerMove={(event) => {
                const current = dragRef.current;
                if (!current || current.index !== index) return;
                if (!current.moving && Math.hypot(event.clientX - current.x, event.clientY - current.y) < 6) return;
                current.moving = true;
                const item = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>('[data-studio-widget-index]');
                current.target = item ? Number(item.dataset.studioWidgetIndex) : index;
                setDragged(index); setTarget(current.target);
              }}
              onPointerUp={() => { const current = dragRef.current; if (current?.moving) move(current.index, current.target); dragRef.current = undefined; setDragged(undefined); setTarget(undefined); }}
              onPointerCancel={() => { dragRef.current = undefined; setDragged(undefined); setTarget(undefined); }} onKeyDown={(event) => { if (event.key === 'ArrowUp' || event.key === 'ArrowDown') { event.preventDefault(); move(index, index + (event.key === 'ArrowUp' ? -1 : 1)); } }}><DotsSixVerticalIcon size={20} /></Button>
            <Button className="min-w-0 flex-1 !justify-start !px-1" variant="ghost" onClick={() => onSelect(index)}><span className="block truncate" aria-label={widget.title}>{widget.title}</span></Button>
          </div>
          <p className="text-xs text-muted truncate">{chartLabel(widget.chart)}</p>
          {resize?.index === index ? <p className="text-xs text-primary">{widgetWidthLabels[widgetWidths.indexOf(resize.width as typeof widgetWidths[number])]}</p> : null}
          <Button className="absolute end-0 bottom-0 !px-1 touch-none cursor-ew-resize" variant="ghost" aria-label={`تغییر عرض ${widget.title}`} onKeyDown={(event) => { if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') { event.preventDefault(); const current = widgetWidths.indexOf(widths[index] as typeof widgetWidths[number]); const next = Math.max(0, Math.min(widgetWidths.length - 1, current + (event.key === 'ArrowLeft' ? 1 : -1))); changeWidth(index, widgetWidths[next]); } }}
            onPointerDown={(event) => { const boardWidth = board.current?.getBoundingClientRect().width; if (!boardWidth || boardWidth < 500) return; event.currentTarget.setPointerCapture(event.pointerId); resizeRef.current = { index, initial: widths[index], width: widths[index], start: event.clientX, boardWidth }; }}
            onPointerMove={(event) => { const current = resizeRef.current; if (!current || current.index !== index) return; const raw = current.initial + (current.start - event.clientX) / current.boardWidth * layoutColumns; const width = widgetWidths.reduce((closest, candidate) => Math.abs(candidate - raw) < Math.abs(closest - raw) ? candidate : closest); current.width = width; setResize({ index, width }); }}
            onPointerUp={() => { const current = resizeRef.current; if (current && current.initial !== current.width) changeWidth(index, current.width); resizeRef.current = undefined; setResize(undefined); }} onPointerCancel={() => { resizeRef.current = undefined; setResize(undefined); }}><ArrowsOutLineHorizontalIcon size={18} /></Button>
        </div>
      </div>)}
    </div>
    {widgets[active] ? <div className="grid gap-3 sm:grid-cols-2"><SelectField id="studio-widget-width" label="عرض بخش" value={String(widths[active])} options={widgetWidths.map((width, index) => ({ value: String(width), label: widgetWidthLabels[index] }))} onChange={(event) => changeWidth(active, Number(event.target.value))} />
      <SelectField id="studio-widget-height" label="ارتفاع بخش" value={String(widgets[active].placement?.row_span ?? 1)} options={[{ value: '1', label: 'خودکار' }, { value: '2', label: 'دو ردیف' }, { value: '3', label: 'سه ردیف' }]} onChange={(event) => onChange(packWidgets(widgets.map((widget, index) => index === active ? { ...widget, placement: { ...(widget.placement ?? { row: 0, column: 0, column_span: widths[index] }), row_span: Number(event.target.value) } } : widget), widths), active)} /></div> : null}
  </Panel>;
}
