import { ArrowsOutLineHorizontalIcon } from '@phosphor-icons/react/dist/csr/ArrowsOutLineHorizontal';
import { DotsSixVerticalIcon } from '@phosphor-icons/react/dist/csr/DotsSixVertical';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { PencilSimpleIcon } from '@phosphor-icons/react/dist/csr/PencilSimple';
import { EyeIcon } from '@phosphor-icons/react/dist/csr/Eye';
import { CopyIcon } from '@phosphor-icons/react/dist/csr/Copy';
import { ArrowUpIcon } from '@phosphor-icons/react/dist/csr/ArrowUp';
import { ArrowDownIcon } from '@phosphor-icons/react/dist/csr/ArrowDown';
import { DatabaseIcon } from '@phosphor-icons/react/dist/csr/Database';
import { TrashIcon } from '@phosphor-icons/react/dist/csr/Trash';
import { useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { SkeletonRows } from '@/components/ui/states';
import { toPersianDigits } from '@/lib/format';
import { SelectField } from '@/components/ui/selection';
import type { StudioWidget } from '@/lib/api/report-studio';
import { chartLabel } from '@/lib/report-widget-catalog';
import { gridColumns, layoutColumns, packWidgets, widgetGridStyle, widgetWidth, widgetWidths, widgetWidthLabels } from '@/lib/report-widget-layout';
import { cn } from '@/lib/cn';

export function StudioLayout({ widgets, active, onSelect, onChange, onUndo, canUndo, onEdit, onRemove, onPreview, disabled, sources, renderSection, previewing }: {
  sources: { value: string; label: string }[]; renderSection: (index: number) => React.ReactNode; previewing: boolean;
  onPreview: (index: number) => void;
  onEdit: (index: number) => void; onRemove: (index: number) => void; disabled: boolean;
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
  function copy(index: number) {
    const widgetsCopy = [...widgets];
    const original = widgets[index];
    widgetsCopy.splice(index + 1, 0, { ...original, title: `کپی ${original.title}`.slice(0, 120) });
    onChange(packWidgets(widgetsCopy), index + 1);
  }
  function changeWidth(index: number, width: number) {
    onChange(packWidgets(widgets, widths.map((value, candidate) => candidate === index ? width : value)), index);
  }
  return <Panel className="min-w-0 space-y-3" aria-label="بخش‌های گزارش">
    <PanelTitle actions={<div className="flex flex-wrap gap-2">
      {canUndo && <Button variant="secondary" disabled={disabled} onClick={onUndo}>بازگردانی چیدمان</Button>}
      <Button id="studio-add-section" icon={<PlusIcon size={18} />} disabled={disabled || widgets.length >= 32}
        onClick={() => onEdit(widgets.length)}>افزودن بخش</Button>
    </div>}>بخش‌های گزارش <span className="text-sm text-muted">{toPersianDigits(String(widgets.length))}</span></PanelTitle>
    <fieldset disabled={disabled} className="min-w-0 space-y-3">
    <div ref={board} className="grid min-w-0 grid-cols-1 gap-4 lg:[grid-template-columns:repeat(120,minmax(0,1fr))]" dir="rtl">
      {display.map((widget, index) => {
        const source = sources.find(item => item.value === widget.source);
        const result = renderSection(index);
        return <article key={index} aria-label={widget.title} style={{ '--widget-column': widgetGridStyle(widget, layoutColumns).gridColumn, '--widget-row': widgetGridStyle(widget, layoutColumns).gridRow } as React.CSSProperties}
        className="min-w-0 lg:[grid-column:var(--widget-column)] lg:[grid-row:var(--widget-row)]" data-studio-widget-index={index}>
        <div className={cn('relative flex h-full min-h-48 flex-col rounded-panel border border-border bg-surface transition-colors motion-control', active === index && 'ring-2 ring-primary', target === index && dragged !== index && 'ring-2 ring-primary')}>
          <div className="flex min-w-0 flex-wrap items-center gap-1 border-b border-border p-3">
            <Button id={`studio-layout-move-${index}`} className="shrink-0 !px-1 touch-none cursor-grab active:cursor-grabbing" variant="ghost" aria-label={`جابه‌جایی ${widget.title}`}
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
            <Button className="min-w-0 flex-1 !justify-start !px-1 text-start" variant="ghost" aria-pressed={active === index} onClick={() => onSelect(index)}>
              <span className="min-w-0">
                <span className="block truncate text-foreground">{widget.title}</span>
                <span className="block text-xs leading-5 text-muted">
                  {source ? `${source.label} · ${toPersianDigits(String(widget.columns.length))} فیلد · ${chartLabel(widget.chart)}` : 'منبع داده را انتخاب کنید'}
                </span>
              </span>
            </Button>
            <Button variant="soft" className="shrink-0 !px-1" aria-label={`ویرایش ${widget.title}`} onClick={() => onEdit(index)}>
              <PencilSimpleIcon size={18} />
            </Button>
            <RowActions label={`عملیات ${widget.title}`} actions={[
              { id: 'preview', label: 'پیش‌نمایش بخش', icon: <EyeIcon size={16} />, disabled: !source || disabled, onSelect: () => onPreview(index) },
              { id: 'up', label: 'انتقال به بالا', icon: <ArrowUpIcon size={16} />, disabled: !index || disabled, onSelect: () => move(index, index - 1) },
              { id: 'down', label: 'انتقال به پایین', icon: <ArrowDownIcon size={16} />, disabled: index === widgets.length - 1 || disabled, onSelect: () => move(index, index + 1) },
              { id: 'copy', label: 'تکثیر بخش', icon: <CopyIcon size={16} />, disabled: widgets.length >= 32 || disabled, onSelect: () => copy(index) },
              { id: 'remove', label: 'حذف بخش', icon: <TrashIcon size={16} />, destructive: true, disabled, onSelect: () => onRemove(index) },
            ]} />
          </div>
          <div className="min-w-0 flex-1 p-3">
            {previewing ? <SkeletonRows rows={3} /> : result ?? <div className="flex min-h-28 items-center justify-center">
              {source ? <Button variant="secondary" icon={<EyeIcon size={18} />} aria-label={`پیش‌نمایش ${widget.title}`} onClick={() => onPreview(index)}>پیش‌نمایش بخش</Button>
                : <Button icon={<DatabaseIcon size={18} />} onClick={() => onEdit(index)}>انتخاب داده‌ها</Button>}
            </div>}
          </div>
          {resize?.index === index ? <p className="text-xs text-primary">{widgetWidthLabels[widgetWidths.indexOf(resize.width as typeof widgetWidths[number])]}</p> : null}
          <Button className="self-end !px-1 touch-none cursor-ew-resize" variant="ghost" aria-label={`تغییر عرض ${widget.title}`} onKeyDown={(event) => { if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') { event.preventDefault(); const current = widgetWidths.indexOf(widths[index] as typeof widgetWidths[number]); const next = Math.max(0, Math.min(widgetWidths.length - 1, current + (event.key === 'ArrowLeft' ? 1 : -1))); changeWidth(index, widgetWidths[next]); } }}
            onPointerDown={(event) => { const boardWidth = board.current?.getBoundingClientRect().width; if (!boardWidth || boardWidth < 500) return; event.currentTarget.setPointerCapture(event.pointerId); resizeRef.current = { index, initial: widths[index], width: widths[index], start: event.clientX, boardWidth }; }}
            onPointerMove={(event) => { const current = resizeRef.current; if (!current || current.index !== index) return; const raw = current.initial + (current.start - event.clientX) / current.boardWidth * layoutColumns; const width = widgetWidths.reduce((closest, candidate) => Math.abs(candidate - raw) < Math.abs(closest - raw) ? candidate : closest); current.width = width; setResize({ index, width }); }}
            onPointerUp={() => { const current = resizeRef.current; if (current && current.initial !== current.width) changeWidth(index, current.width); resizeRef.current = undefined; setResize(undefined); }} onPointerCancel={() => { resizeRef.current = undefined; setResize(undefined); }}><ArrowsOutLineHorizontalIcon size={18} /></Button>
        </div>
      </article>;
    })}
    </div>
    {widgets[active] ? <div className="grid gap-3 sm:grid-cols-2"><SelectField id="studio-widget-width" label="عرض بخش" value={String(widths[active])} options={widgetWidths.map((width, index) => ({ value: String(width), label: widgetWidthLabels[index] }))} onChange={(event) => changeWidth(active, Number(event.target.value))} />
      <SelectField id="studio-widget-height" label="ارتفاع بخش" value={String(widgets[active].placement?.row_span ?? 1)} options={[{ value: '1', label: 'خودکار' }, { value: '2', label: 'دو ردیف' }, { value: '3', label: 'سه ردیف' }]} onChange={(event) => onChange(packWidgets(widgets.map((widget, index) => index === active ? { ...widget, placement: { ...(widget.placement ?? { row: 0, column: 0, column_span: widths[index] }), row_span: Number(event.target.value) } } : widget), widths), active)} /></div> : null}
    </fieldset>
  </Panel>;
}
