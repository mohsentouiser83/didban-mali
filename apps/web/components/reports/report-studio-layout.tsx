import { MoveHorizontalIcon as ArrowsOutLineHorizontalIcon } from '@solar-icons/react/linear/move-horizontal';
import { MoveVerticalIcon as ArrowsOutLineVerticalIcon } from '@solar-icons/react/linear/move-vertical';
import { MaximizeIcon as ArrowsOutIcon } from '@solar-icons/react/linear/maximize';
import { GripVerticalIcon as DotsSixVerticalIcon } from '@solar-icons/react/bold/grip-vertical';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { CopyIcon } from '@solar-icons/react/line-duotone/copy';
import { ArrowUpIcon } from '@solar-icons/react/linear/arrow-up';
import { ArrowDownIcon } from '@solar-icons/react/linear/arrow-down';
import { DatabaseIcon } from '@solar-icons/react/line-duotone/database';
import { TrashBinTrashIcon as TrashIcon } from '@solar-icons/react/linear/trash-bin-trash';
import { useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { CompactToolButton } from '@/components/ui/table-tools';
import { toPersianDigits } from '@/lib/format';
import { nextWidgetId, type DraftWidget } from '@/lib/report-studio-draft';
import { chartLabel } from '@/lib/report-widget-catalog';
import { layoutColumns, packWidgets, widgetWidths } from '@/lib/report-widget-layout';
import { cn } from '@/lib/cn';

const rowHeight = 224;

type Size = { width: number; height: number };
type Edge = 'width' | 'height' | 'both';
const handles = [
  { edge: 'width', label: 'تغییر عرض', icon: ArrowsOutLineHorizontalIcon, position: 'end-2 top-1/2 -translate-x-1/2 -translate-y-1/2 cursor-ew-resize max-lg:hidden' },
  { edge: 'height', label: 'تغییر ارتفاع', icon: ArrowsOutLineVerticalIcon, position: 'bottom-2 start-1/2 translate-x-1/2 translate-y-1/2 cursor-ns-resize' },
  { edge: 'both', label: 'تغییر عرض و ارتفاع', icon: ArrowsOutIcon, position: 'bottom-2 end-2 -translate-x-1/2 translate-y-1/2 cursor-nesw-resize max-lg:hidden' },
] as const;

export function StudioLayout({ widgets, active, onSelect, onChange, onUndo, canUndo, onEdit, onRemove, disabled, sources, renderSection }: {
  sources: { value: string; label: string }[]; renderSection: (index: number) => React.ReactNode;
  onEdit: (index: number) => void; onRemove: (index: number) => void; disabled: boolean;
  widgets: DraftWidget[]; active: number; onSelect: (index: number) => void; onChange: (widgets: DraftWidget[], active: number) => void; onUndo: () => void; canUndo: boolean;
}) {
  const board = useRef<HTMLDivElement>(null);
  const [dragged, setDragged] = useState<number>();
  const [target, setTarget] = useState<number>();
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{ index: number; x: number; y: number; target: number; moving: boolean } | undefined>(undefined);
  const [resize, setResize] = useState<Size & { index: number }>();
  const resizeRef = useRef<{ index: number; start: Size; x: number; y: number; boardWidth: number } | undefined>(undefined);
  const packed = packWidgets(widgets);
  const sizes = packed.map(({ placement }) => ({ width: placement!.column_span, height: placement!.row_span }));
  const widths = sizes.map(size => size.width);

  function resized(index: number, size: Size) {
    const next = widgets.map((widget, position) => position !== index ? widget : {
      ...widget, placement: { row: 0, column: 0, column_span: size.width, row_span: size.height },
    });
    return packWidgets(next, widths.map((width, position) => index === position ? size.width : width));
  }
  const display = resize ? resized(resize.index, resize) : packed;

  const boardRows = Math.max(0, ...display.map(({ placement }) => placement!.row + placement!.row_span));

  function changeSize(index: number, size: Size) {
    if (size.width !== sizes[index].width || size.height !== sizes[index].height) {
      onChange(resized(index, size), index);
    }
  }

  function pointerSize(edge: Edge, x: number, y: number) {
    const drag = resizeRef.current;
    if (!drag) return;
    const raw = drag.start.width + (drag.x - x) / drag.boardWidth * layoutColumns;
    const width = edge === 'height' ? drag.start.width : widgetWidths.reduce((closest, candidate) =>
      Math.abs(candidate - raw) < Math.abs(closest - raw) ? candidate : closest);
    const height = edge === 'width' ? drag.start.height : Math.max(1, Math.min(3, drag.start.height + Math.round((y - drag.y) / rowHeight)));
    return { index: drag.index, width, height };
  }

  function resetResize() {
    resizeRef.current = undefined;
    setResize(undefined);
  }

  function resetDrag() {
    dragRef.current = undefined;
    setDragged(undefined);
    setTarget(undefined);
    setOffset({ x: 0, y: 0 });
  }

  function resizeByKey(index: number, edge: Edge, event: React.KeyboardEvent) {
    const horizontal = edge !== 'height' && (event.key === 'ArrowLeft' || event.key === 'ArrowRight');
    const vertical = edge !== 'width' && (event.key === 'ArrowUp' || event.key === 'ArrowDown');
    if (!horizontal && !vertical) return;
    event.preventDefault();
    const size = sizes[index];
    const current = widgetWidths.findIndex(width => width === size.width);
    const next = Math.max(0, Math.min(widgetWidths.length - 1, current + (event.key === 'ArrowLeft' ? 1 : -1)));
    const height = Math.max(1, Math.min(3, size.height + (event.key === 'ArrowDown' ? 1 : -1)));
    changeSize(index, { width: horizontal ? widgetWidths[next] : size.width, height: vertical ? height : size.height });
  }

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
    widgetsCopy.splice(index + 1, 0, { ...original, editorId: nextWidgetId(widgets), title: `کپی ${original.title}`.slice(0, 120) });
    onChange(packWidgets(widgetsCopy), index + 1);
  }

  return <Panel className="min-w-0 space-y-3" aria-label="بخش‌های گزارش">
    <PanelTitle actions={<div className="flex flex-wrap gap-2">
      {canUndo && <Button variant="secondary" disabled={disabled} onClick={onUndo}>بازگردانی چیدمان</Button>}
      <Button id="studio-add-section" icon={<PlusIcon size={18} />} disabled={disabled || widgets.length >= 32}
        onClick={() => onEdit(widgets.length)}>افزودن بخش</Button>
    </div>}>بخش‌های گزارش <span className="text-sm text-muted">{toPersianDigits(String(widgets.length))}</span></PanelTitle>
    <fieldset disabled={disabled} className="min-w-0 space-y-3">
      <div ref={board} className="relative min-w-0 lg:h-[var(--board-height)] transition-[height] motion-control"
        style={{ '--board-height': `${boardRows * rowHeight}px` } as React.CSSProperties} dir="rtl">
        {display.map((widget, index) => {
          const source = sources.find(item => item.value === widget.source);
          const result = renderSection(index);
          const placement = widget.placement!;
          return <article key={widget.editorId} aria-label={widget.title} style={{
            '--section-start': `${placement.column / layoutColumns * 100}%`,
            '--section-top': `${placement.row * rowHeight}px`,
            '--section-width': `${placement.column_span / layoutColumns * 100}%`,
            '--section-height': `${placement.row_span * rowHeight}px`,
            '--drag-x': `${offset.x}px`,
            '--drag-y': `${offset.y}px`,
          } as React.CSSProperties}
          className={cn('group relative min-w-0 p-2 h-[var(--section-height)] lg:absolute lg:start-[var(--section-start)] lg:top-[var(--section-top)] lg:w-[var(--section-width)]',
            'motion-safe:transition-[inset-inline-start,top,width,height,translate] motion-control', active === index && 'z-10',
            dragged === index && 'pointer-events-none z-20 motion-safe:translate-x-(--drag-x) motion-safe:translate-y-(--drag-y) motion-safe:transition-none',
            resize?.index === index && 'motion-safe:duration-(--duration-press)')} data-studio-widget-index={index}>
          <div className={cn('flex h-full min-h-0 flex-col rounded-panel border border-border bg-surface motion-safe:transition-[border-color,box-shadow,opacity] motion-control',
            active === index && 'ring-2 ring-primary', target === index && dragged !== index && 'ring-2 ring-primary',
            dragged === index && 'opacity-85 shadow-overlay')}>
            <div className="flex min-w-0 flex-wrap items-center gap-1 border-b border-border p-3">
              <Button id={`studio-layout-move-${index}`} className="shrink-0 !px-1 touch-none cursor-grab active:cursor-grabbing" variant="ghost" aria-label={`جابه‌جایی ${widget.title}`}
                onPointerDown={(event) => {
                  if (event.button !== 0 || !event.isPrimary) return;
                  event.currentTarget.setPointerCapture(event.pointerId);
                  dragRef.current = { index, x: event.clientX, y: event.clientY, target: index, moving: false };
                }}
                onPointerMove={(event) => {
                  const current = dragRef.current;
                  if (!current || current.index !== index || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
                  if (!current.moving && Math.hypot(event.clientX - current.x, event.clientY - current.y) < 6) return;
                  current.moving = true;
                  const item = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>('[data-studio-widget-index]');
                  current.target = item ? Number(item.dataset.studioWidgetIndex) : index;
                  setDragged(index);
                  setTarget(current.target);
                  setOffset({ x: event.clientX - current.x, y: event.clientY - current.y });
                }}
                onPointerUp={() => {
                  const current = dragRef.current;
                  if (current?.moving) move(current.index, current.target);
                  resetDrag();
                }}
                onPointerCancel={resetDrag} onLostPointerCapture={resetDrag}
                onKeyDown={(event) => { if (event.key === 'ArrowUp' || event.key === 'ArrowDown') { event.preventDefault(); move(index, index + (event.key === 'ArrowUp' ? -1 : 1)); } }}><DotsSixVerticalIcon size={20} /></Button>
              <Button className="min-w-0 flex-1 !justify-start !px-1 text-start" variant="ghost" aria-pressed={active === index} onClick={() => onSelect(index)}>
                <span className="min-w-0">
                  <span className="block truncate text-foreground">{widget.title}</span>
                  <span className="block text-xs leading-5 text-muted">
                    {source ? `${source.label} · ${toPersianDigits(String(widget.columns.length))} فیلد · ${chartLabel(widget.chart)}` : 'منبع داده را انتخاب کنید'}
                  </span>
                </span>
              </Button>
              <CompactToolButton label={`ویرایش ${widget.title}`} icon={<PencilSimpleIcon size={16} />}
                className="shrink-0 min-h-7 min-w-7 pointer-coarse:min-h-11 pointer-coarse:min-w-11"
                onClick={() => onEdit(index)} />
              <RowActions label={`عملیات ${widget.title}`} actions={[
                { id: 'up', label: 'انتقال به بالا', icon: <ArrowUpIcon size={16} />, disabled: !index || disabled, onSelect: () => move(index, index - 1) },
                { id: 'down', label: 'انتقال به پایین', icon: <ArrowDownIcon size={16} />, disabled: index === widgets.length - 1 || disabled, onSelect: () => move(index, index + 1) },
                { id: 'copy', label: 'تکثیر بخش', icon: <CopyIcon size={16} />, disabled: widgets.length >= 32 || disabled, onSelect: () => copy(index) },
                { id: 'remove', label: 'حذف بخش', icon: <TrashIcon size={16} />, destructive: true, disabled, onSelect: () => onRemove(index) },
              ]} />
            </div>
            <div className="min-h-0 min-w-0 flex-1 overflow-y-auto p-3 pb-6">
              {result ?? (!source && <div className="flex h-full min-h-14 items-center justify-center">
                <Button icon={<DatabaseIcon size={18} />} onClick={() => onEdit(index)}>انتخاب داده‌ها</Button>
              </div>)}
            </div>
          </div>
          {active === index && !disabled && handles.map(({ edge, label, icon: Icon, position }) =>
            <CompactToolButton key={edge} label={`${label} ${widget.title}`} icon={<Icon size={14} />}
              className={cn('absolute z-10 touch-none border border-border bg-surface pointer-coarse:min-h-11 pointer-coarse:min-w-11',
                'transition-[opacity,background-color,color] motion-control group-hover:opacity-100 focus-visible:opacity-100 pointer-coarse:group-focus-within:opacity-100',
                resize?.index !== index && 'opacity-0', position)}
              onKeyDown={event => resizeByKey(index, edge, event)}
              onPointerDown={event => {
                if (event.button !== 0 || !board.current) return;
                event.currentTarget.setPointerCapture(event.pointerId);
                resizeRef.current = { index, start: sizes[index], x: event.clientX, y: event.clientY, boardWidth: board.current.clientWidth };
              }}
              onPointerMove={event => {
                if (!event.currentTarget.hasPointerCapture(event.pointerId)) return;
                const next = pointerSize(edge, event.clientX, event.clientY);
                if (next && (next.width !== (resize ?? sizes[index]).width || next.height !== (resize ?? sizes[index]).height)) {
                  setResize(next);
                }
              }}
              onPointerUp={event => {
                const next = pointerSize(edge, event.clientX, event.clientY);
                if (next) changeSize(index, next);
                resetResize();
              }}
              onLostPointerCapture={resetResize} onPointerCancel={resetResize} />
          )}
        </article>;
      })}
      </div>
    </fieldset>
  </Panel>;
}
