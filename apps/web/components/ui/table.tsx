'use client';

import { SortVerticalIcon as ArrowsDownUpIcon } from '@solar-icons/react/linear/sort-vertical';
import { ArrowDownIcon } from '@solar-icons/react/linear/arrow-down';
import { ArrowUpIcon } from '@solar-icons/react/linear/arrow-up';
import { DoubleAltArrowDownIcon as CaretDoubleDownIcon } from '@solar-icons/react/linear/double-alt-arrow-down';
import { DoubleAltArrowUpIcon as CaretDoubleUpIcon } from '@solar-icons/react/linear/double-alt-arrow-up';
import { AltArrowLeftIcon as CaretLeftIcon } from '@solar-icons/react/linear/alt-arrow-left';
import { AltArrowRightIcon as CaretRightIcon } from '@solar-icons/react/linear/alt-arrow-right';
import { BookmarkIcon as BookmarkSimpleIcon } from '@solar-icons/react/line-duotone/bookmark';
import { Columns2Icon as ColumnsIcon } from '@solar-icons/react/line-duotone/columns-2';
import { MinimizeIcon as CornersInIcon } from '@solar-icons/react/linear/minimize';
import { MaximizeIcon as CornersOutIcon } from '@solar-icons/react/linear/maximize';
import { FilterIcon as FunnelSimpleIcon } from '@solar-icons/react/linear/filter';
import { PinIcon as PushPinIcon } from '@solar-icons/react/linear/pin';
import { CloseIcon as XIcon } from '@solar-icons/react/linear/close';
import { cloneElement, useEffect, useId, useRef, useState, type HTMLAttributes, type ReactNode, type TdHTMLAttributes, type ThHTMLAttributes, type PointerEvent as ReactPointerEvent } from 'react';
import { cn } from '@/lib/cn';
import { useOptionalCompany } from '@/components/workspace/company-access-provider';
import { usePathname } from 'next/navigation';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { Button } from './button';
import { EmptyState } from './states';
import { ListStatistics, type RowStatistics } from './list-statistics';
import { AmountField } from './amount-field';
import { journalDateToIso } from '@/lib/journal-format';
import { toPersianDigits } from '@/lib/format';
import { Dialog } from './dialog';
import { OverlayPresence } from './overlay-presence';
import { Popover } from './popover';
import { useReveal } from './reveal';
import { SearchInput, TextField } from './field';
import { useTableSelection, type RowBatch } from './table-selection';
import { CheckboxField, SelectField } from './selection';
import { CompactToolButton, TableExchangeSlot, TableToolButton, TableToolGroup, TableToolbarScope, useTableExchangeScope } from './table-tools';
import { columnType, compareTableValues, elements, matchesColumn, normalizeTableText, tableText, type ColumnFilter, type ColumnType, type TableTreeNode, numericTableValue } from './table-data';

type ServerFilter = { value: string; options: string[]; onChange: (value: string) => void } | { condition: ColumnFilter; onConditionChange: (filter: ColumnFilter) => void; validate?: (filter: ColumnFilter) => string | undefined; exact?: boolean; maximumOnly?: boolean };
type ServerSearch = { value: string; onChange: (value: string) => void };
type View = { hidden: number[]; pinned: number[]; order: number[]; widths: Record<number, number>; sort: { index: number; direction: 1 | -1 } | null };
const initialView: View = { hidden: [], pinned: [], order: [], widths: {}, sort: null };

type TableProps = {
  statistics?: ListStatistics;
  onBatchComplete?: () => void;
  treeExpansion?: { open: Set<string>; onChange: (open: Set<string>) => void };
  caption: string; children: ReactNode; className?: string; stickyFirstColumn?: boolean; actions?: ReactNode; interactive?: boolean; searchScope?: 'page' | 'all'; serverSearch?: ServerSearch; serverFilters?: Record<number, ServerFilter>; emptyContent?: ReactNode; tree?: boolean; fixedColumns?: boolean;
};

export function Table(props: TableProps) {
  const scope = useTableExchangeScope();
  return scope ? <TableContent {...props}/> : <TableToolbarScope><TableContent {...props}/></TableToolbarScope>;
}

function TableContent({ caption, children, className, stickyFirstColumn = false, actions, interactive = true, searchScope = 'page', serverSearch, serverFilters, emptyContent, tree = false, fixedColumns = false, treeExpansion, statistics, onBatchComplete }: TableProps) {
  const company = useOptionalCompany();
  const pathname = usePathname();
  const sections = elements(children);
  const head = sections.find(section => section.type === THead || section.type === 'thead');
  const headerRows = elements(head?.props.children);
  const headers = elements(headerRows[0]?.props.children);
  const body = sections.find(section => section.type === 'tbody');
  const rows = elements(body?.props.children);
  const supported = interactive && sections.length === 2 && headerRows.length === 1 && headers.length > 0 && headers.every(header => !header.props.colSpan && !header.props.rowSpan) && rows.every(row => {
    const cells = elements(row.props.children);
    return (row.type === TR || row.type === 'tr') && cells.length === headers.length && cells.every(cell => (cell.type === TD || cell.type === 'td') && !cell.props.colSpan && !cell.props.rowSpan);
  });
  const simple = head && body && sections.length === 2 && headerRows.length === 1 && headers.length > 0 &&
    rows.every(row => row.type === TR || row.type === 'tr');
  const selectable = !supported && simple ? rows.filter(row => {
    const cells = elements(row.props.children);
    return cells.length === headers.length && cells.every(cell => !cell.props.colSpan && !cell.props.rowSpan);
  }) : [];
  const selection = useTableSelection(selectable, JSON.stringify([company?.userId, company?.company.company_id, pathname, caption]), onBatchComplete);
  const pinnedColumn = selectable.length
    ? '[&_thead_th:nth-child(2)]:sticky [&_thead_th:nth-child(2)]:start-(--selection-width) [&_thead_th:nth-child(2)]:bg-primary [&_tbody_tr>:nth-child(2)]:sticky [&_tbody_tr>:nth-child(2)]:start-(--selection-width) [&_tbody_tr>:nth-child(2)]:bg-surface'
    : '[&_thead_th:first-child]:sticky [&_thead_th:first-child]:start-0 [&_thead_th:first-child]:bg-primary [&_tbody_tr>:first-child]:sticky [&_tbody_tr>:first-child]:start-0 [&_tbody_tr>:first-child]:bg-surface';
  const staticContent = !supported && simple && selectable.length > 0 ? <>
    {cloneElement(head, {}, cloneElement(headerRows[0], {}, selection.header, headers, selection.menuHeader))}
    {cloneElement(body, {}, rows.map(row => {
      const state = selection.row(row);
      const cells = elements(row.props.children);
      if (!state.selectable) {
        return cloneElement(row, {}, cells.map(cell => cloneElement(cell, { colSpan: (cell.props.colSpan ?? 1) + 1 + Number(!!selection.menuHeader) })));
      }
      return cloneElement(row, {
        'aria-selected': state.checked,
        className: cn(row.props.className, state.checked && 'bg-primary-soft'),
      }, state.cell, cells, state.menu);
    }))}
  </> : children;
  if (!supported || !head || !body) return <div className={cn('relative min-w-0 overflow-hidden rounded-panel border border-border bg-surface motion-surface', className)}>
    <div className="flex flex-wrap justify-end gap-2 border-b border-border p-3 not-has-[button,a]:hidden">
      <TableToolGroup>{actions}<TableExchangeSlot/></TableToolGroup>
    </div>
    {selection.dialog}
    <div className="relative min-w-0 overflow-x-auto">
      <table className={cn('w-full border-collapse text-sm tabular-nums', stickyFirstColumn && pinnedColumn)}
        style={{ '--selection-width': `${selection.headerWidth}px` } as React.CSSProperties}>
        <caption className="sr-only">{caption}</caption>
        {staticContent}
      </table>
    </div>
    {body && rows.length === 0 && (emptyContent ?? <EmptyState title="ردیفی ثبت نشده است" />)}
  </div>;
  return <InteractiveTable key={JSON.stringify([caption, headers.map(header => tableText(header.props.children))])} caption={caption} head={head} body={body} headers={headers} rows={rows} className={className} stickyFirstColumn={stickyFirstColumn} actions={actions} searchScope={searchScope} serverSearch={serverSearch} serverFilters={serverFilters} emptyContent={emptyContent} tree={tree} fixedColumns={fixedColumns} treeExpansion={treeExpansion} statistics={statistics} onBatchComplete={onBatchComplete} />;
}

function InteractiveTable({ caption, head, body, headers, rows, className, stickyFirstColumn, actions, searchScope, serverSearch, serverFilters, emptyContent, tree, fixedColumns, treeExpansion, statistics, onBatchComplete }: {
  statistics?: ListStatistics;
  onBatchComplete?: () => void;
  treeExpansion?: TableProps['treeExpansion'];
  caption: string; head: ReturnType<typeof elements>[number]; body: ReturnType<typeof elements>[number]; headers: ReturnType<typeof elements>; rows: ReturnType<typeof elements>; className?: string; stickyFirstColumn: boolean; actions?: ReactNode; searchScope: 'page' | 'all'; serverSearch?: ServerSearch; serverFilters?: Record<number, ServerFilter>; emptyContent?: ReactNode; tree: boolean; fixedColumns: boolean;
}) {
  const [localOpen, setLocalOpen] = useState<Set<string>>(() => new Set());
  const openNodes = treeExpansion?.open ?? localOpen;
  const setOpenNodes = treeExpansion?.onChange ?? setLocalOpen;
  const [view, setView] = useState<View>(initialView);
  const pageSizeId = useId();
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);
  const [localSearch, setLocalSearch] = useState('');
  const search = serverSearch?.value ?? localSearch;
  const setSearch = (value: string) => { setPage(0); (serverSearch?.onChange ?? setLocalSearch)(value); };
  const [filters, setFilters] = useState<Record<number, ColumnFilter>>({});
  const setLocalFiltered = useTableExchangeScope()?.setLocalFiltered;
  const localFiltered = Boolean(!serverSearch && search || Object.keys(filters).length);
  useEffect(() => { setLocalFiltered?.(localFiltered); return () => setLocalFiltered?.(false); }, [setLocalFiltered, localFiltered]);
  const [filterIndex, setFilterIndex] = useState<number | null>(null);
  const [filterAnchor, setFilterAnchor] = useState<HTMLElement | null>(null);
  const [columnAnchor, setColumnAnchor] = useState<HTMLElement | null>(null);
  const [dialog, setDialog] = useState<'columns' | 'views' | null>(null);
  const [viewName, setViewName] = useState('');
  const [saved, setSaved] = useState<Record<string, View>>({});
  const company = useOptionalCompany();
  const pathname = usePathname();
  const storageKey = company ? JSON.stringify(['didban-table-views', company.userId, company.company.company_id, pathname, caption, headers.map(header => tableText(header.props.children))]) : null;
  const [storageError, setStorageError] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [draggedColumn, setDraggedColumn] = useState<number | null>(null);
  const [dropColumn, setDropColumn] = useState<number | null>(null);
  const resizeRef = useRef<{ index: number; x: number; width: number; direction: number } | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const [widths, setWidths] = useState<Record<number, number>>({});
  const data = rows.map(row => ({ row, cells: elements(row.props.children) }));
  const values = (cells: typeof headers, index: number) => cells[index]?.props.value ?? tableText(cells[index]?.props.children);
  const columns = headers.map((header, index) => {
    const label = tableText(header.props.children).trim();
    return { index, label, type: serverFilters?.[index] && 'options' in serverFilters[index] ? 'options' as const : headers[index].props.type as ColumnType | undefined ?? columnType(label, data.map(({ cells }) => values(cells, index))), canFilter: !fixedColumns && Boolean(label) && !/^(عملیات|عملیات ردیف|انتخاب|بررسی|جزئیات|رسیدگی|شواهد|ردیف)$/.test(label) };
  });
  const pins = [...new Set([...(stickyFirstColumn ? [0] : []), ...view.pinned])].filter(index => index < columns.length && !view.hidden.includes(index));
  const columnOrder = [...new Set([...view.order, ...columns.map(column => column.index)])].filter(index => index < columns.length);
  const order = [...pins, ...columnOrder.filter(index => !pins.includes(index) && !view.hidden.includes(index))];
  function moveColumn(index: number, direction: -1 | 1) {
    const position = columnOrder.indexOf(index), target = position + direction;
    if (target < 0 || target >= columnOrder.length) return;
    const next = [...columnOrder];
    [next[position], next[target]] = [next[target], next[position]];
    setView(previous => ({ ...previous, order: next }));
  }
  function resizeColumn(index: number, width: number) {
    setView(previous => ({ ...previous, widths: { ...previous.widths, [index]: Math.min(720, Math.max(130, Math.round(width))) } }));
  }
  function startResize(event: ReactPointerEvent<HTMLButtonElement>, index: number) {
    if (event.button !== 0) return;
    event.preventDefault();
    const width = event.currentTarget.closest('th')?.getBoundingClientRect().width;
    if (!width) return;
    resizeRef.current = { index, x: event.clientX, width, direction: getComputedStyle(event.currentTarget).direction === 'rtl' ? -1 : 1 };
    event.currentTarget.setPointerCapture(event.pointerId);
  }
  function dragResize(event: ReactPointerEvent<HTMLButtonElement>) {
    const resize = resizeRef.current;
    if (resize) resizeColumn(resize.index, resize.width + (event.clientX - resize.x) * resize.direction);
  }
  function finishResize() { resizeRef.current = null; }
  function finishDrag(target: number) {
    if (draggedColumn !== null && draggedColumn !== target && !pins.includes(target)) {
      const next = columnOrder.filter(index => index !== draggedColumn);
      next.splice(columnOrder.indexOf(target), 0, draggedColumn);
      setView(previous => ({ ...previous, order: next }));
    }
    setDraggedColumn(null);
    setDropColumn(null);
  }
  function openViews() {
    if (storageKey) {
      try { setSaved(JSON.parse(sessionStorage.getItem(storageKey) ?? '{}')); setStorageError(false); }
      catch { setStorageError(true); }
    }
    setDialog('views');
  }
  function saveViews(next: Record<string, View>) {
    setSaved(next);
    if (!storageKey) return;
    try { sessionStorage.setItem(storageKey, JSON.stringify(next)); setStorageError(false); }
    catch { setStorageError(true); }
  }
  const filtered = data.filter(({ cells }) => {
    const query = serverSearch ? '' : normalizeTableText(search);
    return (!query || columns.some(column => column.canFilter && normalizeTableText(values(cells, column.index)).includes(query))) &&
      Object.entries(filters).every(([index, filter]) => !columns[Number(index)] || matchesColumn(values(cells, Number(index)), filter, columns[Number(index)].type));
  });
  const sortRows = (items: typeof data) => {
    if (!view.sort || !columns[view.sort.index]) return items;
    const { index, direction } = view.sort;
    return [...items].sort((a, b) => direction * compareTableValues(values(a.cells, index), values(b.cells, index), columns[index].type));
  };
  const treeChildren = new Map<string | null, typeof data>();
  const treeNodes = new Map((tree ? data : []).flatMap(item => item.row.props.treeNode ? [[item.row.props.treeNode.id, item.row.props.treeNode] as const] : []));
  const treeMatches = new Set((tree ? filtered : []).flatMap(item => item.row.props.treeNode ? [item.row.props.treeNode.id] : []));
  const filteringTree = tree && Boolean(search || Object.keys(filters).length || Object.values(serverFilters ?? {}).some(control => 'condition' in control ? control.condition.query || control.condition.choices?.length || control.condition.through : control.value));
  if (tree) {
    for (const item of data) {
      const node = item.row.props.treeNode;
      if (!node) continue;
      const parent = node.parentId && treeNodes.has(node.parentId) ? node.parentId : null;
      const siblings = treeChildren.get(parent) ?? [];
      siblings.push(item);
      treeChildren.set(parent, siblings);
      if (filteringTree && treeMatches.has(node.id)) {
        let ancestor = node.parentId;
        while (ancestor && treeNodes.has(ancestor)) {
          treeMatches.add(ancestor);
          ancestor = treeNodes.get(ancestor)!.parentId;
        }
      }
    }
  }
  const branchIds = [...treeChildren.keys()].filter((id): id is string => id !== null);
  type TreeRow = (typeof data)[number] & { depth?: number; collapsed?: boolean; branch?: boolean; open?: boolean };
  function branchRows(parent: string | null, depth = 0, collapsed = false): TreeRow[] {
    return sortRows(treeChildren.get(parent) ?? []).flatMap(item => {
      const node = item.row.props.treeNode!;
      if (filteringTree && !treeMatches.has(node.id)) return [];
      const branch = (treeChildren.get(node.id) ?? []).some(child => !filteringTree || treeMatches.has(child.row.props.treeNode!.id));
      const open = filteringTree || openNodes.has(node.id);
      return [{ ...item, depth, collapsed, branch, open }, ...branchRows(node.id, depth + 1, collapsed || !open)];
    });
  }
  const paginated = !tree && searchScope === 'all' && rows.length > 25;
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const currentPage = Math.min(page, pageCount - 1);
  const sorted = sortRows(filtered);
  const displayedRows: TreeRow[] = tree ? branchRows(null) : paginated ? sorted.slice(currentPage * pageSize, (currentPage + 1) * pageSize) : sorted;
  const activeFilters: Record<number, ColumnFilter> = { ...filters, ...Object.fromEntries(Object.entries(serverFilters ?? {}).map(([key, control]) => [key, 'condition' in control ? control.condition : { query: control.value }] as const).filter(([, filter]) => filter.query || filter.through || ('choices' in filter && filter.choices?.length))) };
  const selection = useTableSelection(
    displayedRows.filter(item => !item.collapsed).map(item => item.row),
    JSON.stringify([storageKey, search, activeFilters, currentPage, pageSize]),
    onBatchComplete,
  );
  useEffect(() => {
    const container = root.current;
    if (!container) return;
    const observe = () => {
      const next: Record<number, number> = {};
      container.querySelectorAll<HTMLTableCellElement>('th[data-table-column]').forEach(cell => { next[Number(cell.dataset.tableColumn)] = cell.getBoundingClientRect().width; });
      setWidths(previous => JSON.stringify(previous) === JSON.stringify(next) ? previous : next);
    };
    const observer = new ResizeObserver(observe);
    const table = container.querySelector('table');
    if (table) observer.observe(table);
    container.querySelectorAll('th[data-table-column]').forEach(cell => observer.observe(cell));
    observe();
    return () => observer.disconnect();
  }, [view.hidden, view.pinned, headers.length]);
  useEffect(() => {
    if (!expanded) return;
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape' && !document.querySelector('dialog[open], :popover-open')) setExpanded(false); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [expanded]);
  function pinOffset(index: number) {
    const position = pins.indexOf(index);
    return position < 0 ? undefined : pins.slice(0, position).reduce((sum, pin) => sum + (widths[pin] ?? 0), selection.headerWidth);
  }
  function applyServerFilter(index: number, filter: ColumnFilter) {
    const control = serverFilters?.[index];
    if (!control) return;
    if ('condition' in control) control.onConditionChange(filter); else control.onChange(filter.query);
  }
  function clearFilter(index: number) { setPage(0); applyServerFilter(index, { query: '' }); setFilters(previous => Object.fromEntries(Object.entries(previous).filter(([key]) => Number(key) !== index))); }
  const results = useReveal<HTMLDivElement>(JSON.stringify([search, activeFilters, view.sort, currentPage, pageSize, filtered.length]), 'results');
  const selectedColumn = filterIndex === null ? null : columns[filterIndex];
  const serverControl = selectedColumn ? serverFilters?.[selectedColumn.index] : undefined;
  const searchLabel = serverSearch || searchScope === 'all' ? 'جست‌وجو در جدول' : 'جست‌وجو در ردیف‌های نمایش‌داده‌شده';
  return <div ref={root} className={cn('min-w-0 rounded-panel border border-border bg-surface motion-surface', expanded && 'fixed inset-0 z-30 flex flex-col overflow-y-auto rounded-none p-3 sm:p-5', className)}>
    {statistics && <ListStatistics statistics={statistics} rows={filtered.map(({ row }) => row.props.statistics ?? {})} />}
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-3 py-3 sm:px-4">
      <div className="w-full sm:w-96">
        <SearchInput
          className="border-border"
          label={searchLabel}
          placeholder="جست‌وجو در جدول"
          value={search}
          onChange={event => setSearch(event.target.value)}
        />
      </div>
      <TableToolGroup>
        {!fixedColumns && <TableToolButton label="نما‌های جدول" icon={<BookmarkSimpleIcon size={18}/>} aria-haspopup="dialog" onClick={openViews} />}
        {tree && <>
          <TableToolButton label="باز کردن همه" icon={<CaretDoubleDownIcon size={18}/>} disabled={filteringTree || !branchIds.length} onClick={() => setOpenNodes(new Set(branchIds))} />
          <TableToolButton label="بستن همه" icon={<CaretDoubleUpIcon size={18}/>} disabled={filteringTree || !branchIds.length} onClick={() => setOpenNodes(new Set())} />
        </>}
        {actions}<TableExchangeSlot/>
        <TableToolButton label={expanded ? 'خروج از تمام‌صفحه' : 'تمام‌صفحه'} aria-pressed={expanded} icon={expanded ? <CornersInIcon size={18}/> : <CornersOutIcon size={18}/>} onClick={() => setExpanded(!expanded)} />
        {!fixedColumns && <TableToolButton label="ستون‌های قابل مشاهده" aria-haspopup="dialog" icon={<ColumnsIcon size={18}/>} aria-expanded={dialog === 'columns'} onClick={event => { setColumnAnchor(event.currentTarget); setDialog('columns'); }} />}
      </TableToolGroup>
    </div>
    {selection.dialog}
    {(search || Object.keys(activeFilters).length > 0) && <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-1 text-xs motion-safe:animate-content-reveal">
      {search && <Button variant="soft" onClick={() => setSearch('')} icon={<XIcon size={14}/>}>{search}</Button>}
      {Object.keys(activeFilters).map(key => <Button key={key} variant="soft" onClick={() => clearFilter(Number(key))} icon={<XIcon size={14}/>}>{columns[Number(key)]?.label}</Button>)}
      <Button variant="ghost" onClick={() => { setSearch(''); setFilters({}); Object.keys(serverFilters ?? {}).forEach(index => applyServerFilter(Number(index), { query: '' })); }}>پاک کردن فیلتر‌ها</Button>
      {searchScope === 'page' && (Object.keys(filters).length > 0 || !serverSearch && search) && <span className="text-muted">فیلتر روی ردیف‌های نمایش‌داده‌شده</span>}
    </div>}
    <div ref={results} className="relative min-w-0 overflow-auto" style={stickyFirstColumn && fixedColumns
      ? { scrollPaddingInlineStart: (widths[0] ?? 0) + selection.headerWidth, scrollPaddingInlineEnd: 12 }
      : undefined}>
      <table className="w-full border-separate border-spacing-0 text-sm tabular-nums">
        <caption className="sr-only">{caption}</caption>
        {cloneElement(head, {}, <tr>{selection.header}{order.map(index => {
          const column = columns[index];
          const offset = pinOffset(index);
          const sort = view.sort?.index === index ? view.sort.direction : null;
          return <TH key={index} data-table-column={index} aria-sort={sort === 1 ? 'ascending' : sort === -1 ? 'descending' : undefined} style={{ insetInlineStart: offset, width: view.widths?.[index], minWidth: view.widths?.[index] }} className={cn('relative border-e border-surface/25 last:border-e-0', offset !== undefined && 'sticky z-[2] bg-primary', draggedColumn === index && 'opacity-60', dropColumn === index && 'bg-primary-hover ring-2 ring-inset ring-surface', headers[index].props.className)}
            onDragOver={event => { if (draggedColumn !== null && column.canFilter && !pins.includes(index)) { event.preventDefault(); setDropColumn(index); } }} onDrop={event => { event.preventDefault(); finishDrag(index); }}>
            <div className={cn("flex items-center gap-1", fixedColumns && index !== 0 ? "justify-center" : "justify-between")}>
              <div className="flex items-center gap-1"><span draggable={column.canFilter && !pins.includes(index)} className={cn(column.canFilter && !pins.includes(index) && 'cursor-grab active:cursor-grabbing')} onDragStart={event => { event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('text/plain', String(index)); setDraggedColumn(index); }} onDragEnd={() => { setDraggedColumn(null); setDropColumn(null); }}>{headers[index].props.children}</span>
              {column.canFilter &&
                <TableToolButton label={`مرتب‌سازی ${column.label}`} aria-pressed={!!sort} className={headerToolClasses} icon={sort === 1 ? <ArrowUpIcon size={14}/> : sort === -1 ? <ArrowDownIcon size={14}/> : <ArrowsDownUpIcon size={14}/>} onClick={() => setView(previous => ({ ...previous, sort: sort === -1 ? null : { index, direction: sort === 1 ? -1 : 1 } }))} />}</div>
              {column.canFilter && <div className="flex items-center gap-0.5"><CompactToolButton className={headerToolClasses} label={`ثابت کردن ${column.label}`} aria-pressed={offset !== undefined} disabled={stickyFirstColumn && index === 0} icon={<PushPinIcon size={14}/>} onClick={() => setView(previous => ({ ...previous, pinned: previous.pinned.includes(index) ? previous.pinned.filter(pin => pin !== index) : [...previous.pinned, index] }))} />
                <TableToolButton label={`فیلتر ${column.label}`} aria-pressed={Boolean(activeFilters[index])} className={headerToolClasses} icon={<FunnelSimpleIcon size={14}/>} aria-haspopup="dialog" aria-expanded={filterIndex === index} onClick={event => { setFilterAnchor(event.currentTarget); setFilterIndex(index); }} />
              </div>}
            </div>
            {column.canFilter && <button type="button" role="separator" aria-label={`تغییر عرض ${column.label}`} aria-orientation="vertical" aria-valuemin={130} aria-valuemax={720} aria-valuenow={Math.round(widths[index] ?? view.widths?.[index] ?? 130)} className="absolute inset-y-1 end-0 z-[4] w-2 cursor-col-resize touch-none rounded motion-safe:transition-colors motion-control hover:bg-surface/35 focus-visible:bg-surface focus-visible:outline-2 focus-visible:outline-surface" onPointerDown={event => startResize(event, index)} onPointerMove={dragResize} onPointerUp={finishResize} onPointerCancel={finishResize} onLostPointerCapture={finishResize} onKeyDown={event => {
              if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
              event.preventDefault();
              const direction = getComputedStyle(event.currentTarget).direction === 'rtl' ? -1 : 1;
              resizeColumn(index, (widths[index] ?? 130) + (event.key === 'ArrowRight' ? 16 : -16) * direction);
            }}/>}
          </TH>;
        })}{selection.menuHeader}</tr>)}
        {cloneElement(body, {}, displayedRows.map(({ row, cells, depth, collapsed, branch, open }) => {
          const state = selection.row(row);
          return cloneElement(row, {
            'aria-selected': state.checked,
            className: cn(row.props.className, state.checked && 'bg-primary-soft', tree && 'data-[collapsed=true]:hidden data-[collapsed=true]:opacity-0 motion-safe:transition-[opacity,display] motion-safe:transition-discrete motion-safe:duration-(--duration-content) motion-safe:ease-(--ease-reveal) motion-safe:starting:opacity-0'),
            'data-collapsed': collapsed || undefined,
            'aria-hidden': collapsed || undefined,
            inert: collapsed || undefined,
          }, state.cell, order.map(index => {
            const offset = pinOffset(index);
            const node = row.props.treeNode;
            const children = tree && index === 0 && node ? (
              <div className="flex items-center gap-1" style={{ paddingInlineStart: (depth ?? 0) * 20 }}>
                {branch ? <Button variant="ghost" className="shrink-0 px-0" aria-label={`${open ? 'بستن' : 'باز کردن'} ${node.label}`} aria-expanded={open} disabled={filteringTree} onClick={() => {
                  const next = new Set(openNodes);
                  if (next.has(node.id)) next.delete(node.id); else next.add(node.id);
                  setOpenNodes(next);
                }} icon={<CaretLeftIcon size={16} aria-hidden className={cn('motion-safe:transition-transform motion-control', open && '-rotate-90')} />} /> : <span aria-hidden className="size-11 shrink-0" />}
                {cells[index].props.children}
              </div>
            ) : cells[index].props.children;
            const animateBranch = tree && fixedColumns && Boolean(depth);
            const content = animateBranch ? (
              <div className={cn(
                'grid motion-safe:transition-[grid-template-rows] motion-safe:duration-(--duration-content) motion-safe:ease-(--ease-reveal)',
                collapsed ? 'grid-rows-[0fr]' : 'grid-rows-[1fr] motion-safe:starting:grid-rows-[0fr]',
              )}>
                <div className="min-h-0 overflow-clip">
                  <div className={index === 0 ? 'py-2.5' : 'py-1'}>{children}</div>
                </div>
              </div>
            ) : children;
            return cloneElement(cells[index], {
              key: index,
              className: cn(
                cells[index].props.className,
                animateBranch && 'py-0',
                offset !== undefined && 'sticky z-[1] motion-safe:transition-colors motion-control group-hover/row-highlight:bg-field group-focus-within/row-highlight:bg-field',
                offset !== undefined && (state.checked ? 'bg-primary-soft' : 'bg-surface'),
              ),
              ...(offset !== undefined ? { style: { insetInlineStart: offset } } : {}),
            } as typeof cells[number]['props'], content);
          }), state.menu);
        }))}
      </table>
    </div>
    {filtered.length === 0 && (rows.length === 0 && emptyContent ? emptyContent : <EmptyState title={localFiltered || serverSearch?.value || Object.keys(activeFilters).length ? 'ردیفی مطابق فیلتر‌ها یافت نشد' : 'ردیفی ثبت نشده است'} />)}
    {paginated && <nav aria-label="صفحه‌بندی جدول" className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-3 py-2 text-sm text-muted motion-surface">
      <span>{toPersianDigits(String(filtered.length))} ردیف</span>
      <div className="flex items-center gap-2"><TableToolButton label="صفحه قبل" disabled={currentPage === 0} icon={<CaretRightIcon size={18}/>} onClick={() => setPage(currentPage - 1)}/><span>صفحه {toPersianDigits(String(currentPage+1))} از {toPersianDigits(String(pageCount))}</span><TableToolButton label="صفحه بعد" disabled={currentPage >= pageCount - 1} icon={<CaretLeftIcon size={18}/>} onClick={() => setPage(currentPage + 1)}/></div>
      <div className="min-w-32"><SelectField id={pageSizeId} label="ردیف در صفحه" value={String(pageSize)} options={[25,50,100].map(size=>({value:String(size),label:toPersianDigits(String(size))}))} onChange={event => { setPageSize(Number(event.target.value)); setPage(0); }}/></div>
    </nav>}
    <OverlayPresence>{dialog === 'columns'  && columnAnchor && <Popover anchor={columnAnchor} title="ستون‌های قابل مشاهده" onClose={() => setDialog(null)}><div className="grid gap-1">
      {columnOrder.map(index => columns[index]).filter(column => column.canFilter).map(column => <div key={column.index} className="flex items-center justify-between gap-2"><CheckboxField key={column.index} id={`table-column-${column.index}`} label={column.label} checked={!view.hidden.includes(column.index)} disabled={stickyFirstColumn && column.index === 0 || !view.hidden.includes(column.index) && order.length <= 1} onChange={() => setView(previous => ({ ...previous, hidden: previous.hidden.includes(column.index) ? previous.hidden.filter(index => index !== column.index) : [...previous.hidden, column.index] }))}/><div className="flex"><TableToolButton label={`انتقال ${column.label} به راست`} disabled={columnOrder.indexOf(column.index) === 0 || pins.includes(column.index)} icon={<CaretRightIcon size={16}/>} onClick={() => moveColumn(column.index, -1)}/><TableToolButton label={`انتقال ${column.label} به چپ`} disabled={columnOrder.indexOf(column.index) === columnOrder.length - 1 || pins.includes(column.index)} icon={<CaretLeftIcon size={16}/>} onClick={() => moveColumn(column.index, 1)}/></div></div>)}
      <Button variant="secondary" onClick={() => setView(initialView)}>بازگردانی ستون‌ها</Button>
    </div></Popover>}</OverlayPresence>
    <OverlayPresence>{dialog === 'views' && <Dialog open title="نما‌های جدول" onClose={() => setDialog(null)}><div className="grid gap-3">
      {Object.entries(saved).map(([name, savedView]) => <div key={name} className="flex gap-2"><Button variant="secondary" className="flex-1" onClick={() => { setView(savedView); setDialog(null); }}>{name}</Button><TableToolButton label={`حذف ${name}`} icon={<XIcon size={18}/>} onClick={() => saveViews(Object.fromEntries(Object.entries(saved).filter(([key]) => key !== name)))}/></div>)}
      {storageError && <p role="alert" className="text-sm text-danger">ذخیرهٔ نما در مرورگر امکان‌پذیر نیست.</p>}
      <TextField id="table-view-name" label="نام نما" value={viewName} maxLength={100} onChange={event => setViewName(event.target.value)}/>
      <Button disabled={!viewName.trim()} onClick={() => { saveViews({ ...saved, [viewName.trim()]: view }); setViewName(''); setDialog(null); }}>ذخیره نمای جاری</Button>
    </div></Dialog>}</OverlayPresence>
    <OverlayPresence>{selectedColumn && filterAnchor && <ColumnFilterDialog anchor={filterAnchor} key={selectedColumn.index} column={selectedColumn} singleOption={Boolean(serverControl && 'options' in serverControl)} validate={serverControl && 'condition' in serverControl ? serverControl.validate : undefined} maximumOnly={Boolean(serverControl && 'condition' in serverControl && serverControl.maximumOnly)} exact={Boolean(serverControl && 'condition' in serverControl && serverControl.exact)} value={activeFilters[selectedColumn.index]} options={(serverControl && 'options' in serverControl ? serverControl.options : undefined) ?? [...new Set(data.map(({ cells }) => values(cells, selectedColumn.index)).filter(Boolean))]} onClose={() => setFilterIndex(null)} onClear={() => { clearFilter(selectedColumn.index); setFilterIndex(null); }} onApply={filter => { if (serverControl) applyServerFilter(selectedColumn.index, filter); else setFilters(previous => ({ ...previous, [selectedColumn.index]: filter })); setPage(0); setFilterIndex(null); }} />}</OverlayPresence>
  </div>;
}

function ColumnFilterDialog({ anchor, column, value, options, singleOption, validate, exact, maximumOnly, onApply, onClear, onClose }: { anchor: HTMLElement; column: { label: string; type: ReturnType<typeof columnType> }; value?: ColumnFilter; options: string[]; singleOption: boolean; exact: boolean; maximumOnly: boolean; validate?: (filter: ColumnFilter) => string | undefined; onApply: (filter: ColumnFilter) => void; onClear: () => void; onClose: () => void }) {
  const [filter, setFilter] = useState<ColumnFilter>(value ?? { query: '', operator: maximumOnly ? 'max' : exact || column.type !== 'text' ? 'equals' : 'contains' });
  const [optionSearch, setOptionSearch] = useState('');
  const range = column.type === 'amount' || column.type === 'date';
  const parse = column.type === 'amount' ? numericTableValue : journalDateToIso;
  const monetary = column.type === 'amount' && /مبلغ|مانده|بدهکار|بستانکار|قیمت|هزینه|درآمد|سود|ارزش/.test(column.label);
  const invalidQuery = range && !!filter.query && parse(filter.query) === null;
  const invalidThrough = range && !!filter.through && parse(filter.through) === null;
  const invalidRange = range && filter.operator === 'range' && Boolean(filter.query && filter.through && !invalidQuery && !invalidThrough && compareTableValues(filter.query, filter.through, column.type) > 0);
  const validationError = invalidRange ? 'مقدار پایان باید از شروع بزرگ‌تر یا برابر باشد.' : validate?.(filter);
  const setQuery = (query: string) => setFilter(previous => ({ ...previous, query }));
  return <Popover anchor={anchor} title={`فیلتر ${column.label}`} onClose={onClose} footer={<div className="flex gap-2"><Button variant="secondary" onClick={onClear}>پاک کردن</Button><Button disabled={invalidQuery || invalidThrough || !!validationError} onClick={() => filter.query || filter.through || filter.choices?.length ? onApply(filter) : onClear()}>اعمال فیلتر</Button></div>}>
    <div className="grid gap-3">
      {column.type === 'options' ? (singleOption ? <SelectField id="table-filter-value" label={column.label} value={filter.query} options={[{ value: '', label: 'همه' }, ...options.map(option => ({ value: option, label: option }))]} onChange={event => setQuery(event.target.value)}/> : <>
        <SearchInput label={`جست‌وجوی ${column.label}`} placeholder="جست‌وجو در گزینه‌ها" value={optionSearch} onChange={event => setOptionSearch(event.target.value)}/>
        <div className="max-h-64 overflow-auto grid gap-1">
          {options.map((option, index) => normalizeTableText(option).includes(normalizeTableText(optionSearch)) && <CheckboxField key={option} id={`table-filter-option-${index}`} label={option} checked={filter.choices?.includes(option) ?? false} onChange={() => setFilter(previous => ({ ...previous, choices: previous.choices?.includes(option) ? previous.choices.filter(choice => choice !== option) : [...(previous.choices ?? []), option] }))}/>)}
        </div>
      </>) : <>
        {!exact && !maximumOnly && <SelectField id="table-filter-operator" label="شرط" value={filter.operator ?? 'equals'} options={range ? [{ value: 'equals', label: 'برابر' }, { value: 'min', label: 'از' }, { value: 'max', label: 'تا' }, { value: 'range', label: 'بازه' }] : [{ value: 'contains', label: 'شامل' }, { value: 'equals', label: 'برابر' }]} onChange={event => setFilter(previous => ({ ...previous, operator: event.target.value as ColumnFilter['operator'], through: '' }))}/>}
        {monetary ? <AmountField id="table-filter-value" label={maximumOnly ? 'تا ' + column.label : filter.operator === 'range' ? 'از' : column.label} error={invalidQuery ? 'مقدار معتبر وارد کنید.' : validationError} value={filter.query} onValueChange={setQuery}/> : <TextField id="table-filter-value" label={maximumOnly ? 'تا ' + column.label : filter.operator === 'range' ? 'از' : column.label} calendar={column.type === 'date'} error={invalidQuery ? 'مقدار معتبر وارد کنید.' : validationError} value={filter.query} onChange={event => setQuery(event.target.value)} inputMode={column.type === 'amount' ? 'decimal' : undefined}/> }
        {filter.operator === 'range' && (monetary ? <AmountField id="table-filter-through" label="تا" error={invalidThrough ? 'مقدار معتبر وارد کنید.' : invalidRange ? validationError : undefined} value={filter.through ?? ''} onValueChange={through => setFilter(previous => ({ ...previous, through }))}/> : <TextField id="table-filter-through" label="تا" calendar={column.type === 'date'} error={invalidThrough ? 'مقدار معتبر وارد کنید.' : invalidRange ? validationError : undefined} value={filter.through ?? ''} onChange={event => setFilter(previous => ({ ...previous, through: event.target.value }))} inputMode={column.type === 'amount' ? 'decimal' : undefined}/>)}
      </>}
    </div>
  </Popover>;
}

const headerToolClasses = cn(
  'min-h-8 min-w-8 max-sm:min-h-11 max-sm:min-w-11 text-surface hover:bg-surface/15 hover:text-surface',
  'focus-visible:outline-surface aria-expanded:bg-surface aria-expanded:text-primary',
  'aria-pressed:bg-surface aria-pressed:text-primary disabled:opacity-100 disabled:aria-pressed:bg-primary-soft',
);

export function THead({ children }: { children: ReactNode }) { return <thead className="sticky top-0 z-[3] bg-primary text-xs text-surface">{children}</thead>; }
export function TH({ className, type, ...props }: ThHTMLAttributes<HTMLTableCellElement> & { type?: ColumnType }) { return <th data-column-type={type} scope="col" className={cn('whitespace-nowrap border-b border-primary-hover px-3 py-2.5 text-start font-medium', className)} {...props} />; }
const rowControls = 'a, button, input, select, textarea, label, summary, [role="button"], [role="link"], [role="checkbox"], [role="menuitem"], [contenteditable], [data-row-control]';

type RowProps = HTMLAttributes<HTMLTableRowElement> & {
  statistics?: RowStatistics;
  batch?: RowBatch;
  treeNode?: TableTreeNode;
  hoverable?: boolean;
  detail?: string | (() => void);
};

export function TR({ className, treeNode, detail, hoverable = true, onClick, ...props }: RowProps) {
  // Statistical inputs stay on the React row and must never reach the DOM.
  delete props.statistics;
  delete props.batch;
  const router = useRouter();

  function openDetail(event: React.MouseEvent<HTMLTableRowElement>) {
    onClick?.(event);
    if (!detail || event.defaultPrevented || event.button !== 0) return;
    const { target, currentTarget } = event;
    if (!(target instanceof Element) || !currentTarget.contains(target) || target.closest(rowControls)) return;
    if (target.closest('tr') !== currentTarget || window.getSelection()?.isCollapsed === false) return;
    if (typeof detail === 'string') router.push(detail);
    else detail();
  }

  return <tr data-tree-node={treeNode?.id}
    className={cn('group', hoverable && 'group/row-highlight hover:bg-field focus-within:bg-field motion-safe:transition-colors motion-control', detail && 'cursor-pointer active:bg-primary-soft [&:active>td]:bg-primary-soft motion-safe:active:duration-(--duration-press)', className)}
    onClick={detail ? openDetail : onClick} {...props} />;
}
export function TD({ className, value, ...props }: TdHTMLAttributes<HTMLTableCellElement> & { value?: string | null }) {
  return <td data-table-value={value ?? undefined} className={cn('border-b border-border/70 px-3 py-2.5 align-middle', className)} {...props} />;
}
