'use client';

import { useEffect, useRef, type InputHTMLAttributes, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { ControlLabel, FieldError, fieldIds } from './field';
import { Select, type SelectProps } from './select';

export function SelectField({ id, label, icon, error, required, ...props }: SelectProps & {
  id: string;
  icon?: ReactNode;
  error?: string | null;
}) {
  const ids = fieldIds(id);
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <ControlLabel htmlFor={id} icon={icon} required={required}>{label}</ControlLabel>
      <Select id={id} label={label} required={required} aria-invalid={error ? true : undefined}
        aria-describedby={error ? ids.error : undefined} {...props} />
      <FieldError id={ids.error}>{error}</FieldError>
    </div>
  );
}

export function CompactSelect(props: SelectProps) {
  return <Select {...props} compact />;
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
        'grid size-5 shrink-0 cursor-pointer appearance-none place-content-center rounded-sm border border-muted bg-surface text-surface transition-colors',
        'checked:border-primary checked:bg-primary indeterminate:border-primary indeterminate:bg-primary disabled:cursor-not-allowed disabled:opacity-55',
        'before:block before:h-2.5 before:w-1.5 before:rotate-45 before:border-b-2 before:border-r-2 before:border-current before:opacity-0 checked:before:opacity-100',
        'indeterminate:before:h-0 indeterminate:before:w-2.5 indeterminate:before:rotate-0 indeterminate:before:border-r-0 indeterminate:before:opacity-100',
        className,
      )}
      {...props}
    />
  );
}

// A labelled checkbox row with a 44 px touch target.
export function CheckboxField({ id, label, ...props }: CheckboxProps & { id: string; label: ReactNode }) {
  return (
    <label htmlFor={id} className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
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
    <div className="flex min-h-11 items-center justify-between gap-4">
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
        className="relative inline-flex min-h-11 w-12 shrink-0 cursor-pointer items-center rounded-control disabled:cursor-not-allowed disabled:opacity-55"
      >
        <span aria-hidden className={cn(
          'inline-flex h-7 w-12 items-center rounded-full border-2 border-transparent transition-colors duration-(--duration-control) ease-(--ease-reveal)',
          checked ? 'bg-primary' : 'bg-border',
        )}>
          <span className={cn(
            'size-6 rounded-full bg-surface shadow-overlay transition-transform duration-(--duration-control) ease-(--ease-reveal)',
            checked ? 'translate-x-5 rtl:-translate-x-5' : 'translate-x-0',
          )} />
        </span>
      </button>
    </div>
  );
}
