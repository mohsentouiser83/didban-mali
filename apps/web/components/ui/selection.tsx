'use client';

import { useEffect, useLayoutEffect, useRef, type InputHTMLAttributes, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { ControlLabel, FieldError, fieldIds } from './field';
import { Select, type SelectProps } from './select';

export function SelectField({ id, label, icon, error, hint, required, ...props }: SelectProps & {
  id: string;
  icon?: ReactNode;
  error?: string | null;
  hint?: string;
}) {
  const ids = fieldIds(id);
  const describedBy = [error ? ids.error : null, hint ? ids.hint : null].filter(Boolean).join(' ');
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <ControlLabel htmlFor={id} icon={icon} required={required}>{label}</ControlLabel>
      <Select id={id} label={label} required={required} aria-invalid={error ? true : undefined}
        aria-describedby={describedBy || undefined} {...props} />
      {hint ? <p id={ids.hint} className="text-sm text-muted">{hint}</p> : null}
      <FieldError id={ids.error}>{error}</FieldError>
    </div>
  );
}

export function ViewTabs<T extends string>({ label, value, options, onChange, disabled, className, panelIdPrefix, initialIndicator }: {
  label: string;
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
  disabled?: boolean;
  className?: string;
  panelIdPrefix?: string;
  initialIndicator?: string;
}) {
  const tablist = useRef<HTMLDivElement>(null);
  const indicator = useRef<HTMLSpanElement>(null);

  const tabLayout = JSON.stringify(options.map(option => [option.value, option.label]));
  useLayoutEffect(() => {
    const list = tablist.current;
    const line = indicator.current;
    if (!list || !line) return;
    const tabs = list.querySelectorAll<HTMLButtonElement>('[role="tab"]');
    const selected = list.querySelector<HTMLButtonElement>('[aria-selected="true"]');
    line.hidden = !selected;
    if (!selected) return;

    // Measure in the tab strip's own coordinates, including wrapped RTL rows.
    const place = (tab: HTMLButtonElement) => {
      line.style.width = `${tab.offsetWidth}px`;
      line.style.translate = `${tab.offsetLeft}px ${tab.offsetTop + tab.offsetHeight - 2}px`;
    };
    const position = () => place(selected);
    if (!line.style.width) {
      // Start at the actual tab, including when a route replaces the strip.
      const previous = Array.from(tabs).find(tab => tab.dataset.value === initialIndicator);
      line.style.transition = 'none';
      place(previous ?? selected);
      void getComputedStyle(line).translate;
      line.style.removeProperty('transition');
    }
    position();
    const observer = new ResizeObserver(position);
    observer.observe(list);
    tabs.forEach(tab => observer.observe(tab));
    return () => observer.disconnect();
  }, [value, tabLayout, initialIndicator]);

  return <div ref={tablist} role="tablist" aria-label={label}
    className={cn('relative flex w-full min-w-0 max-w-full flex-wrap gap-x-2 border-b border-border', className)}>
    {options.map((option, index) => <button key={option.value} type="button" role="tab"
      data-value={option.value}
      id={panelIdPrefix ? `${panelIdPrefix}-tab-${option.value}` : undefined}
      aria-controls={panelIdPrefix ? `${panelIdPrefix}-panel-${option.value}` : undefined}
      aria-selected={value === option.value} tabIndex={value === option.value || (!options.some(item => item.value === value) && index === 0) ? 0 : -1}
      disabled={disabled} onClick={() => onChange(option.value)}
      onKeyDown={event => {
        const rtl = getComputedStyle(event.currentTarget).direction === 'rtl';
        const offset = event.key === 'ArrowLeft' ? (rtl ? 1 : -1) : event.key === 'ArrowRight' ? (rtl ? -1 : 1) : 0;
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? options.length - 1 : offset ? (index + offset + options.length) % options.length : -1;
        if (next < 0) return;
        event.preventDefault();
        tablist.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
        onChange(options[next].value);
      }}
      className={cn('relative min-h-11 max-w-full cursor-pointer border-b-2 border-transparent px-3 text-sm font-medium motion-safe:transition-colors motion-control enabled:active:bg-primary-soft motion-safe:active:duration-(--duration-press) focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-55',
        value === option.value ? 'text-primary forced-colors:border-[Highlight]' : 'text-muted hover:text-foreground hover:border-border')}>
      {option.label}
    </button>)}
    <span ref={indicator} aria-hidden className="pointer-events-none absolute top-0 left-0 h-0.5 bg-primary motion-safe:transition-[width,translate] motion-navigation forced-colors:hidden" />
  </div>;
}

export function CompactSelect(props: SelectProps) {
  return <Select {...props} compact />;
}

export function Radio({ className, ...props }: Omit<InputHTMLAttributes<HTMLInputElement>, 'type'>) {
  return <input type="radio" className={cn('size-5 shrink-0 cursor-pointer accent-primary motion-press focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-55', className)} {...props} />;
}

type CheckboxProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> & { indeterminate?: boolean };

export function Checkbox({ indeterminate = false, className, ...props }: CheckboxProps) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = indeterminate;
  }, [indeterminate]);
  return (
    <input
      ref={ref}
      type="checkbox"
      className={cn(
        'grid size-5 shrink-0 cursor-pointer appearance-none place-content-center rounded-sm border border-muted bg-surface text-surface motion-press',
        'checked:border-primary checked:bg-primary indeterminate:border-primary indeterminate:bg-primary disabled:cursor-not-allowed disabled:opacity-55',
        'before:block before:h-2.5 before:w-1.5 before:rotate-45 before:border-b-2 before:border-r-2 before:border-current before:opacity-0 checked:before:opacity-100',
        'before:motion-safe:scale-50 before:motion-safe:transition-[opacity,scale,rotate] before:motion-control',
        'checked:before:scale-100 indeterminate:before:scale-100 indeterminate:before:h-0 indeterminate:before:w-2.5 indeterminate:before:rotate-0 indeterminate:before:border-r-0 indeterminate:before:opacity-100',
        className,
      )}
      {...props}
    />
  );
}

// A labelled checkbox row with a 44 px touch target.
export function CheckboxField({ id, label, ...props }: CheckboxProps & { id: string; label: ReactNode }) {
  return (
    <label htmlFor={id} className="flex min-h-11 cursor-pointer items-center gap-3 text-sm motion-surface">
      <Checkbox id={id} {...props} />
      <span>{label}</span>
    </label>
  );
}

export function Switch({
  id,
  checked,
  onCheckedChange,
  disabled,
  label,
  description,
}: {
  id: string;
  checked: boolean;
  onCheckedChange: (value: boolean) => void;
  disabled?: boolean;
  label: string;
  description?: string;
}) {
  const descriptionId = description ? `${id}-description` : undefined;
  return (
    <div className="flex min-h-11 items-center justify-between gap-4 motion-surface">
      <div className="min-w-0">
        <label htmlFor={id} className="text-sm font-medium">
          {label}
        </label>
        {description ? (
          <p id={descriptionId} className="text-xs text-muted">
            {description}
          </p>
        ) : null}
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-describedby={descriptionId}
        disabled={disabled}
        onClick={() => onCheckedChange(!checked)}
        className="group relative inline-flex min-h-11 w-12 shrink-0 cursor-pointer items-center rounded-control disabled:cursor-not-allowed disabled:opacity-55"
      >
        <span aria-hidden className={cn(
          'inline-flex h-7 w-12 items-center rounded-full border-2 transition-colors motion-control',
          checked ? 'border-transparent bg-primary' : 'border-muted bg-field-hover',
        )}>
          <span className={cn(
            'size-6 rounded-full bg-surface shadow-overlay motion-safe:transition-[translate,scale] motion-control motion-safe:group-active:scale-90 motion-safe:group-active:duration-(--duration-press)',
            checked ? 'translate-x-5 rtl:-translate-x-5' : 'translate-x-0',
          )} />
        </span>
      </button>
    </div>
  );
}
