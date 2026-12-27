'use client';

import { AltArrowDownIcon } from '@solar-icons/react/linear/alt-arrow-down';
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { isApiError } from '@/lib/api/client';
import { errorMessage } from '@/lib/api/messages';
import { cn } from '@/lib/cn';
import { Button } from './button';
import { Dialog } from './dialog';
import { RowActions } from './row-actions';
import { Checkbox } from './selection';
import { elements, tableText, type TableElement } from './table-data';
import { useToast } from './toast';

export type BatchAction = {
  id: string;
  label: string;
  description: string;
  placement?: 'row' | 'batch' | 'both';
  review?: (signal: AbortSignal) => Promise<ReactNode>;
  destructive?: boolean;
  priority?: number;
  run: () => Promise<unknown>;
};

export type RowBatch = {
  label: string;
  version: number;
  digest?: string;
  actions: BatchAction[];
};

type Entry = { key: string; label: string; actions: BatchAction[] };
type Target = Entry & { action?: BatchAction };
type Result = { key: string; status: 'success' | 'skipped' | 'failed'; reason?: string };
type Job = {
  action: BatchAction;
  targets: Target[];
  single: boolean;
  reviews?: Map<string, ReactNode>;
  reviewError?: { key: string; message: string };
  results?: Result[];
};
const count = (value: number) => value.toLocaleString('fa-IR');

function SelectionBox({ label, checked, partial, onChange, header }: {
  label: string; checked: boolean; partial?: boolean; onChange: () => void; header?: boolean;
}) {
  return <label className="flex size-11 cursor-pointer items-center justify-center">
    <Checkbox aria-label={label} checked={checked} indeterminate={partial} onChange={onChange}
      className={cn(header && 'border-surface checked:border-surface indeterminate:border-surface focus-visible:outline-surface')} />
  </label>;
}

export function useTableSelection(rows: TableElement[], scope: string, onComplete?: () => void) {
  const toast = useToast();
  const [selection, setSelection] = useState({ scope, keys: new Set<string>() });
  const [job, setJob] = useState<Job>();
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const reviewing = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const header = useRef<HTMLTableCellElement>(null);
  const [headerWidth, setHeaderWidth] = useState(44);
  const hasHeader = rows.length > 0;
  useLayoutEffect(() => {
    const cell = header.current;
    if (!cell) return;
    const measure = () => setHeaderWidth(cell.getBoundingClientRect().width);
    const observer = new ResizeObserver(measure);
    observer.observe(cell);
    measure();
    return () => observer.disconnect();
  }, [hasHeader]);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      reviewing.current?.abort();
    };
  }, []);

  const entries = new Map<TableElement, Entry>();
  for (const row of rows) {
    const batch = row.props.batch;
    const title = batch?.label ?? row.props.treeNode?.label;
    const label = title ?? elements(row.props.children).slice(0, 2)
      .map(cell => tableText(cell.props.children).trim()).filter(Boolean).join('، ');
    entries.set(row, {
      key: JSON.stringify([row.key, batch?.version ?? tableText(row.props.children), batch?.digest]),
      label: label || count(entries.size + 1),
      actions: batch?.actions ?? [],
    });
  }
  const visible = [...entries.values()];
  const selected = visible.filter(entry => selection.keys.has(entry.key));
  if (selection.scope !== scope || selection.keys.size !== selected.length) {
    setSelection({ scope, keys: new Set(selection.scope === scope ? selected.map(entry => entry.key) : []) });
  }
  const actions = new Map<string, BatchAction>();
  for (const entry of selected) {
    for (const action of entry.actions) {
      if (action.placement !== 'row') actions.set(action.id, action);
    }
  }
  const hasMenus = visible.some(entry => entry.actions.some(hasRowAction));

  function select(keys: Set<string>) {
    setSelection({ scope, keys });
  }

  async function open(action: BatchAction, single?: Entry) {
    const targets = (single ? [single] : selected).map(entry => ({
      ...entry,
      action: entry.actions.find(item => item.id === action.id && (single || item.placement !== 'row')),
    }));
    targets.sort((a, b) => (a.action?.priority ?? 0) - (b.action?.priority ?? 0));
    const current = { action, targets, single: !!single };
    setJob(current);
    if (!targets.some(target => target.action?.review)) return;
    const controller = new AbortController();
    reviewing.current = controller;
    const reviews = new Map<string, ReactNode>();
    for (const target of targets) {
      if (!target.action?.review) continue;
      try {
        reviews.set(target.key, await target.action.review(controller.signal));
      } catch (error) {
        if (controller.signal.aborted) return;
        setJob({ ...current, reviewError: { key: target.key, message: errorMessage(error) } });
        if (isApiError(error) && error.status === 409) onComplete?.();
        return;
      }
      if (controller.signal.aborted) return;
    }
    setJob({ ...current, reviews });
  }

  function close() {
    if (running.current) return;
    reviewing.current?.abort();
    if (job?.results && !failed) toast.success(`${job.action.label} · ${outcomeLabel}`);
    setJob(undefined);
  }

  async function submit(current: Job) {
    if (running.current || current.results) return;
    running.current = true;
    setBusy(true);
    const results: Result[] = [];
    let expired = false;
    for (const { key, action } of current.targets) {
      if (!mounted.current) return;
      if (expired) {
        results.push({ key, status: 'skipped', reason: 'نشست به پایان رسیده است.' });
      } else if (!action) {
        results.push({ key, status: 'skipped', reason: 'این عملیات برای ردیف در دسترس نیست.' });
      } else {
        try {
          await action.run();
          results.push({ key, status: 'success' });
        } catch (error) {
          expired = isApiError(error) && error.status === 401;
          results.push({ key, status: 'failed', reason: expired ? 'نشست به پایان رسیده است.' : errorMessage(error) });
        }
      }
      setJob({ ...current, results: [...results] });
    }
    if (!mounted.current) return;
    running.current = false;
    setBusy(false);
    const remaining = current.single ? new Set(selection.keys) : new Set<string>();
    for (const result of results) {
      if (result.status === 'success') remaining.delete(result.key);
      else if (!current.single) remaining.add(result.key);
    }
    select(remaining);
    if (!expired) onComplete?.();
  }

  const all = selected.length === visible.length;
  const affected = job?.targets.filter(target => target.action).length ?? 0;
  const outcomes = job?.results ?? [];
  const successes = outcomes.filter(result => result.status === 'success').length;
  const skipped = outcomes.filter(result => result.status === 'skipped').length;
  const failed = outcomes.length - successes - skipped;
  const outcomeLabel = `${count(successes)} موفق، ${count(skipped)} کنارگذاشته‌شده، ${count(failed)} ناموفق`;
  const pending = job?.targets.some(target => target.action?.review) && !job.reviews && !job.reviewError;
  const stale = job && !job.results && job.targets.some(target => !(job.single ? visible : selected).some(entry =>
    entry.key === target.key && entry.actions.some(action => action.id === job.action.id &&
      (job.single || action.placement !== 'row')) === !!target.action));
  const resultByKey = new Map(outcomes.map(result => [result.key, result]));
  function menuActions(items: BatchAction[], entry?: Entry) {
    return items.map(action => ({
      id: action.id, label: action.label, destructive: action.destructive,
      onSelect: () => void open(action, entry),
    }));
  }
  const dialog = (
    <Dialog open={!!job} onClose={close} size={job?.action.review ? 'lg' : 'md'}
      returnFocusFallback={() => header.current?.querySelector('input') ?? null}
      title={job ? job.single ? job.action.label : `${job.action.label} · ${count(affected)} ردیف` : ''}
      footer={job && (job.results && !busy ? <Button onClick={close}>بستن نتیجه</Button> : <>
        <Button data-initial-focus variant="cancel" disabled={busy} onClick={close}>انصراف</Button>
        <Button variant={job.action.destructive ? 'destructive' : 'primary'} busy={busy} disabled={stale || pending || !!job.reviewError}
          onClick={() => void submit(job)}>تأیید {job.action.label}</Button>
      </>)}>
      {job && <div className="space-y-3 text-sm leading-7">
        {job.results ? <p role="status">{busy
          ? `در حال پردازش ${count(outcomes.length)} از ${count(job.targets.length)}`
          : outcomeLabel}</p> : <>
          <p>{job.action.description}</p>
          {pending && <p role="status">در حال دریافت اطلاعات برای بازبینی…</p>}
          {affected < job.targets.length && <p className="text-muted">{count(job.targets.length - affected)} ردیف از عملیات کنار گذاشته می‌شود.</p>}
          {stale && <p role="alert" className="text-danger">ردیف‌ها تغییر کرده‌اند. دوباره انتخاب کنید.</p>}
        </>}
        <ul className="divide-y divide-border">
          {job.targets.map(target => {
            const result = resultByKey.get(target.key);
            return <li key={target.key} className="wrap-anywhere py-2">
              {job.reviews?.has(target.key) && !job.results ? job.reviews.get(target.key) : target.label}
              {job.reviewError?.key === target.key && <p role="alert" className="text-danger">{job.reviewError.message}</p>}
              {result?.reason ? <p className="text-danger">{result.reason}</p> : result ? <span className="ms-2 text-primary">انجام شد</span>
                : !target.action && <span className="ms-2 text-muted">خارج از عملیات</span>}
            </li>;
          })}
        </ul>
      </div>}
    </Dialog>
  );

  return {
    headerWidth: hasHeader ? headerWidth : 0,
    dialog,
    menuHeader: hasMenus && <th scope="col" className="sticky end-0 z-[2] w-11 min-w-11 border-b border-primary-hover bg-primary">
      <span className="sr-only">عملیات</span>
    </th>,
    header: hasHeader && <th ref={header} scope="col" className="sticky start-0 z-[2] w-11 min-w-11 border-b border-primary-hover bg-primary p-0">
      <div className="flex w-max items-center">
        <SelectionBox header label="انتخاب همهٔ ردیف‌های این صفحه" checked={all} partial={!all && selected.length > 0}
          onChange={() => select(new Set(all ? [] : visible.map(entry => entry.key)))} />
        {actions.size > 0 && <div className="pe-2 py-1 motion-surface">
          <RowActions label={`عملیات گروهی، ${count(selected.length)} ردیف انتخاب‌شده`}
            actions={menuActions([...actions.values()])}
            trigger={<>
              <span className="hidden sm:inline">عملیات گروهی</span>
              <span className="tabular-nums">{count(selected.length)}</span>
              <AltArrowDownIcon size={16} aria-hidden />
            </>} />
        </div>}
      </div>
    </th>,
    row(row: TableElement) {
      const entry = entries.get(row);
      const checked = !!entry && selection.keys.has(entry.key);
      const menu = entry?.actions.filter(hasRowAction);
      return {
        menu: hasMenus && <td data-row-control className={cn(
          'sticky end-0 z-[1] w-11 min-w-11 border-b border-border/70 p-0 text-center',
          'group-hover/row-highlight:bg-field group-focus-within/row-highlight:bg-field',
          checked ? 'bg-primary-soft' : 'bg-surface',
        )}>
          {entry && menu?.length ? <RowActions label={`عملیات ${entry.label}`} actions={menuActions(menu, entry)} /> : null}
        </td>,
        checked,
        selectable: !!entry,
        cell: visible.length > 0 && <td data-row-control className={cn('sticky start-0 z-[1] w-11 border-b border-border/70 p-0', checked ? 'bg-primary-soft' : 'bg-surface')}>
          {entry && <SelectionBox label={`انتخاب ${entry.label}`} checked={checked} onChange={() => {
            const keys = new Set(selection.keys);
            if (checked) keys.delete(entry.key); else keys.add(entry.key);
            select(keys);
          }} />}
        </td>,
      };
    },
  };
}

function hasRowAction(action: BatchAction) {
  return action.placement === 'row' || action.placement === 'both';
}
