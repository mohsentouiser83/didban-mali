'use client';

import { CaretDownIcon } from '@phosphor-icons/react/dist/csr/CaretDown';
import { useState, type ReactNode } from 'react';
import { cn } from '@/lib/cn';
import { ControlLabel, FieldError, SearchInput, controlClasses } from './field';
import { Popover } from './popover';
import { CheckboxField } from './selection';
import type { SelectOption } from './select';

export function MultiSelectField({ id, label, options, value, onChange, icon, disabled, error }: {
  id: string;
  label: string;
  options: SelectOption[];
  value: string[];
  onChange: (value: string[]) => void;
  icon?: ReactNode;
  disabled?: boolean;
  error?: string | null;
}) {
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const [query, setQuery] = useState('');
  const selected = options.filter(option => value.includes(option.value));
  const filtered = options.filter(option => option.label.toLowerCase().includes(query.trim().toLowerCase()));
  return <div className="flex min-w-0 flex-col gap-1.5">
    <ControlLabel htmlFor={id} icon={icon}>{label}</ControlLabel>
    <button id={id} type="button" disabled={disabled} aria-haspopup="dialog" aria-expanded={Boolean(anchor)}
      aria-describedby={[`${id}-selection`, error ? `${id}-error` : null].filter(Boolean).join(' ')}
      className={cn(controlClasses, 'flex items-center justify-between gap-2 text-start', anchor && 'border-primary', error && 'border-danger bg-danger-soft')}
      onClick={event => { setQuery(''); setAnchor(anchor ? null : event.currentTarget); }}>
      <span id={`${id}-selection`} className={cn('min-w-0 flex-1 wrap-anywhere py-2', !selected.length && 'text-muted')}>
        {selected.length ? selected.map(option => option.label).join('، ') : 'انتخاب دسترسی‌ها'}
      </span>
      <CaretDownIcon size={16} aria-hidden className="shrink-0 text-muted" />
    </button>
    {anchor && <Popover anchor={anchor} title={label} onClose={() => setAnchor(null)} width={Math.max(anchor.clientWidth, 240)}>
      {options.length > 8 && <SearchInput label="جست‌وجوی گزینه‌ها" value={query} onChange={event => setQuery(event.target.value)} />}
      {filtered.map(option => <CheckboxField key={option.value} id={`${id}-${option.value}`} label={option.label}
        checked={value.includes(option.value)} disabled={disabled}
        onChange={event => onChange(event.target.checked ? [...value, option.value] : value.filter(item => item !== option.value))} />)}
      {!filtered.length && <p className="py-2 text-sm text-muted">گزینه‌ای یافت نشد.</p>}
    </Popover>}
    <FieldError id={`${id}-error`}>{error}</FieldError>
  </div>;
}
