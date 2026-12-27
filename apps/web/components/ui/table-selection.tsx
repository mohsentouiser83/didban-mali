'use client';

import { useEffect, useRef, useState } from 'react';
import { isApiError } from '@/lib/api/client';
import { errorMessage } from '@/lib/api/messages';
import { cn } from '@/lib/cn';
import { Button } from './button';
import { Dialog } from './dialog';
import { Checkbox } from './selection';
import { elements, tableText, type TableElement } from './table-data';

export type BatchAction = {
  id: string;
  label: string;
  description: string;
  destructive?: boolean;
  priority?: number;
  run: () => Promise<unknown>;
};

export type RowBatch = {
  label: string;
  version: number;
  actions: BatchAction[];
};

type Entry = { key: string; label: string; actions: BatchAction[] };
type Target = Entry & { action?: BatchAction };
type Result = { key: string; status: 'success' | 'skipped' | 'failed'; reason?: string };
type Job = { action: BatchAction; targets: Target[]; results?: Result[] };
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
  const [selection, setSelection] = useState({ scope, keys: new Set<string>(), only: false });
  const [job, setJob] = useState<Job>();
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const mounted = useRef(false);
  const header = useRef<HTMLTableCellElement>(null);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const entries = new Map<TableElement, Entry>();
  for (const row of rows) {
    const batch = row.props.batch;
    const title = batch?.label ?? row.props.treeNode?.label;
    const label = title ?? elements(row.props.children).slice(0, 2)
      .map(cell => tableText(cell.props.children).trim()).filter(Boolean).join('، ');
    entries.set(row, {
      key: JSON.stringify([row.key, batch?.version ?? tableText(row.props.children)]),
      label: label || count(entries.size + 1),
      actions: batch?.actions ?? [],
    });
  }
  const visible = [...entries.values()];
  const selected = visible.filter(entry => selection.keys.has(entry.key));
  if (selection.scope !== scope || selection.keys.size !== selected.length) {
    setSelection({ scope, keys: new Set(selection.scope === scope ? selected.map(entry => entry.key) : []), only: false });
  }
  const actions = new Map<string, BatchAction>();
  for (const entry of selected) {
    for (const action of entry.actions) actions.set(action.id, action);
  }

  function select(keys: Set<string>) {
    setSelection({ scope, keys, only: keys.size > 0 && selection.only });
  }

  function open(action: BatchAction) {
    const targets = selected.map(entry => ({ ...entry, action: entry.actions.find(item => item.id === action.id) }));
    targets.sort((a, b) => (a.action?.priority ?? 0) - (b.action?.priority ?? 0));
    setJob({ action, targets });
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
    select(new Set(results.filter(result => result.status !== 'success').map(result => result.key)));
    if (!expired) onComplete?.();
  }

  const all = selection.only || selected.length === visible.length;
  const affected = job?.targets.filter(target => target.action).length ?? 0;
  const outcomes = job?.results ?? [];
  const successes = outcomes.filter(result => result.status === 'success').length;
  const skipped = outcomes.filter(result => result.status === 'skipped').length;
  const failed = outcomes.length - successes - skipped;
  const stale = job && !job.results && job.targets.some(target => !selected.some(entry =>
    entry.key === target.key && entry.actions.some(action => action.id === job.action.id) === !!target.action));
  const resultByKey = new Map(outcomes.map(result => [result.key, result]));
  const toolbar = <>
    {selected.length > 0 && <div role="group" aria-label="عملیات ردیف‌های انتخاب‌شده"
      className="flex w-full flex-wrap items-center gap-2 rounded-control bg-primary-soft px-3 py-1 text-sm">
      <span role="status" className="font-medium">{count(selected.length)} ردیف انتخاب شد</span>
      <Button variant="ghost" aria-pressed={selection.only} onClick={() => setSelection({ ...selection, only: !selection.only })}>
        {selection.only ? 'نمایش همهٔ ردیف‌ها' : 'فقط انتخاب‌شده‌ها'}
      </Button>
      {[...actions.values()].map(action => <Button key={action.id} variant={action.destructive ? 'destructive' : 'secondary'}
        aria-haspopup="dialog" onClick={() => open(action)}>{action.label}</Button>)}
      <Button variant="ghost" onClick={() => { select(new Set()); header.current?.querySelector('input')?.focus(); }}>لغو انتخاب</Button>
    </div>}
    <Dialog open={!!job} onClose={() => { if (!running.current) setJob(undefined); }}
      returnFocusFallback={() => header.current?.querySelector('input') ?? null}
      title={job ? `${job.action.label} ${count(affected)} ردیف` : ''}
      footer={job && (job.results && !busy ? <Button onClick={() => setJob(undefined)}>بستن نتیجه</Button> : <>
        <Button data-initial-focus variant="cancel" disabled={busy} onClick={() => setJob(undefined)}>انصراف</Button>
        <Button variant={job.action.destructive ? 'destructive' : 'primary'} busy={busy} disabled={stale}
          onClick={() => void submit(job)}>تأیید {job.action.label}</Button>
      </>)}>
      {job && <div className="space-y-3 text-sm leading-7">
        {job.results ? <p role="status">{busy
          ? `در حال پردازش ${count(outcomes.length)} از ${count(job.targets.length)}`
          : `${count(successes)} موفق، ${count(skipped)} کنارگذاشته‌شده، ${count(failed)} ناموفق`}</p> : <>
          <p>{job.action.description}</p>
          {affected < job.targets.length && <p className="text-muted">{count(job.targets.length - affected)} ردیف از عملیات کنار گذاشته می‌شود.</p>}
          {stale && <p role="alert" className="text-danger">ردیف‌ها تغییر کرده‌اند. دوباره انتخاب کنید.</p>}
        </>}
        <ul className="divide-y divide-border">
          {job.targets.map(target => {
            const result = resultByKey.get(target.key);
            return <li key={target.key} className="wrap-anywhere py-2">
              {target.label}
              {result?.reason ? <p className="text-danger">{result.reason}</p> : result ? <span className="ms-2 text-primary">انجام شد</span>
                : !target.action && <span className="ms-2 text-muted">خارج از عملیات</span>}
            </li>;
          })}
        </ul>
      </div>}
    </Dialog>
  </>;

  return {
    toolbar,
    header: visible.length > 0 && <th ref={header} scope="col" className="sticky start-0 z-[2] w-11 min-w-11 border-b border-primary-hover bg-primary p-0">
      <SelectionBox header label="انتخاب همهٔ ردیف‌های این صفحه" checked={all} partial={!all && selected.length > 0}
        onChange={() => select(new Set(all ? [] : visible.map(entry => entry.key)))} />
    </th>,
    row(row: TableElement) {
      const entry = entries.get(row);
      const checked = !!entry && selection.keys.has(entry.key);
      return {
        checked,
        selectable: !!entry,
        hidden: selection.only && !checked,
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
