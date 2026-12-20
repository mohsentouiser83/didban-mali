'use client';

import { useId, useLayoutEffect, useRef } from 'react';
import { cn } from '@/lib/cn';

type Option<T extends string> = { value: T; label: string };
type Choices<T extends string> = {
  label: string;
  value: T;
  options: readonly Option<T>[];
  onChange: (value: T) => void;
  disabled?: boolean;
  className?: string;
};

export function ChoiceField<T extends string>({ label, value, options, onChange, disabled, className }: Choices<T>) {
  const name = useId();
  return <fieldset disabled={disabled} className={cn('min-w-0 space-y-2', className)}>
    <legend className="text-sm font-medium">{label}</legend>
    <div className="flex flex-wrap gap-2">
      {options.map(option => <label key={option.value} className="relative min-w-0">
        <input type="radio" name={name} value={option.value} checked={value === option.value}
          onChange={() => onChange(option.value)} className="peer sr-only" />
        <span className="flex min-h-11 cursor-pointer items-center rounded-control border border-border bg-field px-3 text-sm transition-colors motion-control peer-checked:border-primary peer-checked:bg-primary-soft peer-checked:text-primary peer-focus-visible:ring-2 peer-focus-visible:ring-primary peer-disabled:cursor-not-allowed peer-disabled:opacity-55">
          {option.label}
        </span>
      </label>)}
    </div>
  </fieldset>;
}

export function ViewTabs<T extends string>({label,value,options,onChange,disabled,className}: Choices<T>) {
  const name = useId();
  const listRef = useRef<HTMLDivElement>(null);
  const indicatorRef = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const list = listRef.current;
    const indicator = indicatorRef.current;
    if (!list || !indicator) return;
    const position = () => {
      const selected = list.querySelector<HTMLInputElement>('input:checked')?.parentElement;
      if (!selected) return;
      const inlineStart = getComputedStyle(list).direction === 'rtl'
        ? list.clientWidth - selected.offsetLeft - selected.offsetWidth
        : selected.offsetLeft;
      indicator.style.insetInlineStart = `${inlineStart}px`;
      indicator.style.top = `${selected.offsetTop + selected.offsetHeight - 2}px`;
      indicator.style.inlineSize = `${selected.offsetWidth}px`;
      indicator.style.opacity = '1';
    };
    position();
    const observer = new ResizeObserver(position);
    observer.observe(list);
    for (const label of list.querySelectorAll('label')) observer.observe(label);
    return () => observer.disconnect();
  }, [value, options.length]);
  return <fieldset disabled={disabled} className={cn('min-w-0 border-b border-border', className)}>
    <legend className="sr-only">{label}</legend>
    <div ref={listRef} className="relative flex flex-wrap gap-x-4">
      {options.map(option => <label key={option.value} className="relative min-w-0">
        <input type="radio" name={name} value={option.value} checked={value === option.value}
          onChange={() => onChange(option.value)} className="peer sr-only"/>
        <span className="flex min-h-11 cursor-pointer items-center border-b-2 border-transparent px-2 text-sm text-muted transition-colors motion-navigation hover:text-primary peer-checked:font-medium peer-checked:text-primary peer-focus-visible:ring-2 peer-focus-visible:ring-primary">
          {option.label}
        </span>
      </label>)}
      <span ref={indicatorRef} aria-hidden="true" className="pointer-events-none absolute start-0 top-0 h-0.5 w-0 rounded-full bg-primary opacity-0 motion-safe:transition-[inset-inline-start,top,inline-size] motion-navigation"/>
    </div>
  </fieldset>;
}
