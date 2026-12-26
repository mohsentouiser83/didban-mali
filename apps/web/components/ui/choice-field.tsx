'use client';

import { useId } from 'react';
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
    <div className="flex flex-wrap gap-2 motion-surface">
      {options.map(option => <label key={option.value} className="relative min-w-0">
        <input type="radio" name={name} value={option.value} checked={value === option.value}
          onChange={() => onChange(option.value)} className="peer sr-only" />
        <span className="flex min-h-11 cursor-pointer items-center rounded-control border border-input-border bg-white px-3 text-sm motion-press hover:border-primary peer-checked:border-primary peer-checked:bg-primary-soft peer-checked:text-primary peer-focus-visible:ring-2 peer-focus-visible:ring-primary peer-disabled:cursor-not-allowed peer-disabled:opacity-55 peer-disabled:active:scale-100">
          {option.label}
        </span>
      </label>)}
    </div>
  </fieldset>;
}
