'use client';

import { AltArrowDownIcon as CaretDownIcon } from '@solar-icons/react/linear/alt-arrow-down';
import { CheckIcon } from '@solar-icons/react/linear/check';
import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode, type SelectHTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

import { controlClasses, SearchInput } from './field';
import { useReveal } from './reveal';

export type SelectOption = { value: string; label: string };
export type SelectProps = Omit<SelectHTMLAttributes<HTMLSelectElement>, 'multiple' | 'size' | 'children'> & {
  options: SelectOption[];
  remote?: {
    results: SelectOption[];
    loading: boolean;
    error?: string;
    more: boolean;
    onSearch: (term: string, page: number) => void;
  };
  placeholder?: string;
  label: string;
  compact?: boolean;
  triggerIcon?: ReactNode;
};

function normalize(text: string) {
  return text.toLowerCase().replace(/ي/g, 'ی').replace(/ك/g, 'ک').replace(/[۰-۹]/g, digit => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit))).trim();
}

// The native select retains form submission, required validation and change-event
// semantics. Its visible trigger and top-layer options use the Didban theme.
export function Select({ id, label, options, remote, placeholder, className, compact = false, triggerIcon, value, defaultValue, disabled, required, name, form, onChange, onBlur, 'aria-invalid': invalid, 'aria-describedby': describedBy, ...props }: SelectProps) {
  const generatedId = useId();
  const controlId = id ?? generatedId;
  const listId = `${controlId}-options`;
  const trigger = useRef<HTMLButtonElement>(null);
  const native = useRef<HTMLSelectElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const [uncontrolled, setUncontrolled] = useState(String(defaultValue ?? (placeholder !== undefined ? '' : options[0]?.value ?? '')));
  const [open, setOpen] = useState(false);
  const [hasOpened, setHasOpened] = useState(false);
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const [active, setActive] = useState(0);
  const [missing, setMissing] = useState(false);
  const selected = String(value ?? uncontrolled);
  const emptyOption = options.find(option => option.value === '');
  const prompt = placeholder ?? emptyOption?.label ?? 'انتخاب کنید';
  const choices = !required && placeholder !== undefined && !emptyOption
    ? [{ value: '', label: placeholder }, ...options]
    : options.filter(option => !required || option.value !== '');
  const current = choices.find(option => option.value === selected);
  const selectionLabel = useReveal<HTMLSpanElement>(current?.label ?? prompt);
  const showMissing = missing && (!current || current.value === '');
  const searchable = Boolean(remote) || choices.length > 8;
  const filtered = remote
    ? [...(!required && !query && !page ? choices.filter(option => !option.value) : []), ...remote.results]
    : choices.filter(option => normalize(option.label).includes(normalize(query)));
  const nativeOptions = remote
    ? [...choices.filter(option => !filtered.some(row => row.value === option.value)), ...filtered]
    : choices;
  const index = Math.min(active, Math.max(0, filtered.length - 1));
  const activeId = filtered.length ? `${listId}-${index}` : undefined;

  const place = useCallback(() => {
    const anchor = trigger.current?.getBoundingClientRect();
    const element = popup.current;
    if (!anchor || !element) return;
    if (anchor.bottom < 0 || anchor.top > window.innerHeight) {
      if (element.matches(':popover-open')) element.hidePopover();
      return;
    }
    const edge = 8;
    const gap = 4;
    const below = window.innerHeight - anchor.bottom - edge - gap;
    const above = anchor.top - edge - gap;
    const upward = below < 240 && above > below;
    element.dataset.placement = upward ? 'above' : 'below';
    const width = Math.min(Math.max(anchor.width, compact ? 0 : 200), window.innerWidth - edge * 2);
    const preferredLeft = getComputedStyle(trigger.current!).direction === 'rtl' ? anchor.right - width : anchor.left;
    const left = Math.min(Math.max(edge, preferredLeft), window.innerWidth - width - edge);
    const origin = Math.min(Math.max(0, anchor.left + anchor.width / 2 - left), width);
    Object.assign(element.style, {
      width: `${width}px`, right: 'auto', left: `${left}px`,
      transformOrigin: `${origin}px ${upward ? 'bottom' : 'top'}`,
      top: upward ? 'auto' : `${anchor.bottom + gap}px`,
      bottom: upward ? `${window.innerHeight - anchor.top + gap}px` : 'auto',
      maxHeight: `${Math.min(360, Math.max(0, upward ? above : below))}px`,
    });
  }, [compact]);

  useEffect(() => {
    if (!open) return;
    const reposition = () => place();
    window.addEventListener('resize', reposition);
    window.addEventListener('scroll', reposition, true);
    return () => {
      window.removeEventListener('resize', reposition);
      window.removeEventListener('scroll', reposition, true);
    };
  }, [open, place]);

  function close(restoreFocus = false) {
    if (popup.current?.matches(':popover-open')) popup.current.hidePopover();
    setOpen(false);
    if (restoreFocus) trigger.current?.focus();
  }

  function show() {
    if (disabled || !popup.current) return;
    setQuery('');
    setPage(0);
    remote?.onSearch('', 0);
    setActive(Math.max(0, choices.findIndex(option => option.value === selected)));
    place();
    popup.current.showPopover();
    setHasOpened(true);
    setOpen(true);
    requestAnimationFrame(() => {
      if (!popup.current?.matches(':popover-open')) return;
      if (searchable) search.current?.focus({ preventScroll: true });
      popup.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
    });
  }

  function choose(option: SelectOption) {
    const element = native.current;
    if (element && option.value !== selected) {
      element.value = option.value;
      element.dispatchEvent(new Event('change', { bubbles: true }));
    }
    close(true);
  }

  function move(next: number) {
    const target = Math.max(0, Math.min(next, filtered.length - 1));
    setActive(target);
    document.getElementById(`${listId}-${target}`)?.scrollIntoView({ block: 'nearest' });
  }

  function handleKey(event: KeyboardEvent<HTMLElement>) {
    if (open && event.target instanceof HTMLButtonElement && event.target !== trigger.current && ['Enter', ' '].includes(event.key)) return;
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    } else if (event.key === 'Tab' && open) {
      close(true);
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open) show();
      else move(index + (event.key === 'ArrowDown' ? 1 : -1));
    } else if (open && (event.key === 'Home' || event.key === 'End') && event.target !== search.current) {
      event.preventDefault();
      move(event.key === 'Home' ? 0 : filtered.length - 1);
    } else if (open && (event.key === 'Enter' || (event.key === ' ' && event.target !== search.current))) {
      event.preventDefault();
      if (filtered[index]) choose(filtered[index]);
    }
  }

  return (
    <div className="relative min-w-0" onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) close();
    }}>
      <button ref={trigger} id={controlId} type="button" role="combobox" aria-label={label}
        aria-expanded={open} aria-controls={listId} aria-activedescendant={open && !searchable ? activeId : undefined}
        aria-required={required || undefined} aria-invalid={invalid || showMissing || undefined} aria-describedby={[describedBy, showMissing && !invalid ? `${controlId}-required` : undefined].filter(Boolean).join(' ') || undefined} disabled={disabled}
        className={cn(controlClasses, 'flex cursor-pointer items-center justify-between gap-2 text-start', compact && 'text-xs', className)}
        onClick={() => open ? close(true) : show()} onKeyDown={handleKey}
        data-initial-focus={('data-initial-focus' in props) ? true : undefined}>
        {triggerIcon && <span aria-hidden className="shrink-0 text-muted">{triggerIcon}</span>}
        <span ref={selectionLabel} className={cn('min-w-0 flex-1 truncate', !current && 'text-muted')}>{current?.label ?? prompt}</span>
        <CaretDownIcon aria-hidden size={16} className={cn('shrink-0 text-muted motion-safe:transition-transform motion-control', open && 'rotate-180')} />
      </button>
      <select ref={native} tabIndex={-1} aria-hidden="true" className="sr-only pointer-events-none" name={name} form={form}
        value={current ? selected : ''} disabled={disabled} required={required} onChange={event => { setUncontrolled(event.target.value); setMissing(false); onChange?.(event); }} onBlur={onBlur}
        onInvalid={event => {
          event.preventDefault();
          setMissing(true);
          if (!event.currentTarget.form || event.currentTarget.form.querySelector(':invalid') === event.currentTarget) trigger.current?.focus();
        }}>
        {!choices.some(option => option.value === '') ? <option value="" disabled>{prompt}</option> : null}
        {nativeOptions.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
      <div ref={popup} popover="auto" onToggle={event => {
        if (event.newState === 'closed' && !event.currentTarget.matches(':popover-open')) setOpen(false);
      }} inert={!open} className="motion-menu fixed m-0 overflow-hidden rounded-control border border-border bg-surface p-1 text-foreground shadow-overlay open:flex open:flex-col"
        onKeyDown={handleKey}>
        {hasOpened && searchable ? <div className="shrink-0 p-1"><SearchInput ref={search} label="جست‌وجوی گزینه‌ها" value={query} onChange={event => { setQuery(event.target.value); setPage(0); remote?.onSearch(event.target.value, 0); setActive(0); }}
          role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list" aria-activedescendant={activeId} placeholder="جست‌وجو" /></div> : null}
        <div id={listId} role="listbox" aria-label={label} className="min-h-0 overflow-y-auto overscroll-contain">
          {hasOpened && filtered.map((option, position) => <div key={option.value} id={`${listId}-${position}`} role="option" aria-selected={option.value === selected}
            onPointerMove={() => setActive(position)} onMouseDown={event => event.preventDefault()} onClick={() => choose(option)}
            className={cn('flex min-h-11 cursor-pointer items-center gap-2 rounded-control py-2 leading-6 motion-press', compact ? 'px-2 text-xs' : 'px-3 text-sm', position === index && 'bg-field-hover', option.value === selected && 'bg-primary-soft font-medium text-primary')}>
            <span className="min-w-0 flex-1 wrap-anywhere">{option.label}</span>
            {option.value === selected ? <CheckIcon size={16} strokeWidth={2.25} aria-hidden className="shrink-0 motion-surface" /> : null}
          </div>)}
          {remote?.loading ? <p role="status" className="px-3 py-2 text-sm text-muted motion-surface">در حال دریافت…</p> : null}
          {remote?.error ? <p role="alert" className="px-3 py-2 text-sm text-danger motion-surface">{remote.error}</p> : null}
          {hasOpened && !remote?.loading && !remote?.error && !filtered.length ? <p role="status" className="px-3 py-2 text-sm text-muted motion-surface">گزینه‌ای یافت نشد.</p> : null}
        </div>
        {remote && (page > 0 || remote.more) && <div className="flex shrink-0 justify-between">
          {[-1, 1].map(step => <button key={step} type="button" disabled={remote.loading || (step < 0 ? !page : !remote.more)}
            className="min-h-11 px-3 text-sm text-primary motion-press disabled:opacity-50 disabled:active:scale-100 focus-visible:outline-2 focus-visible:outline-primary"
            onClick={() => {
              setPage(page + step);
              setActive(0);
              remote.onSearch(query, page + step);
              search.current?.focus();
            }}>{step < 0 ? 'قبلی' : 'بعدی'}</button>)}
        </div>}
      </div>
      {showMissing && !invalid ? <p id={`${controlId}-required`} role="alert" className="mt-1 text-sm text-danger">یک گزینه انتخاب کنید.</p> : null}
    </div>
  );
}
