'use client';

import { CaretDownIcon } from '@phosphor-icons/react';
import { useEffect, useRef, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

import { ControlLabel, controlClasses, FieldError, fieldIds } from './field';

// design.md Selection Controls. Native controls stay inside these primitives.

type SelectFieldProps = Omit<SelectHTMLAttributes<HTMLSelectElement>, 'id'> & {
  id: string;
  label: string;
  icon?: ReactNode;
  error?: string | null;
  options: { value: string; label: string }[];
  /** Optional prompt shown while no value is chosen; it cannot be selected back. */
  placeholder?: string;
};

export function SelectField({ id, label, icon, error, required, options, placeholder, className, ...props }: SelectFieldProps) {
  const ids = fieldIds(id);
  return (
    <div className="flex flex-col gap-1.5">
      <ControlLabel htmlFor={id} icon={icon} required={required}>
        {label}
      </ControlLabel>
      <div className="relative">
        <select
          id={id}
          required={required}
          aria-required={required || undefined}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? ids.error : undefined}
          className={cn(controlClasses, 'appearance-none pe-10', className)}
          {...props}
        >
          {placeholder !== undefined ? (
            <option value="" disabled>
              {placeholder}
            </option>
          ) : null}
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <CaretDownIcon
          aria-hidden
          size={16}
          className="pointer-events-none absolute end-3 top-1/2 -translate-y-1/2 text-muted"
        />
      </div>
      <FieldError id={ids.error}>{error}</FieldError>
    </div>
  );
}

// Compact select for dense grids. It has no visible label, so an accessible
// name is required; it keeps the 44 px touch target.
export function CompactSelect({
  label,
  options,
  className,
  ...props
}: Omit<SelectHTMLAttributes<HTMLSelectElement>, 'aria-label'> & {
  label: string;
  options: { value: string; label: string }[];
}) {
  return (
    <div className="relative">
      <select
        aria-label={label}
        className={cn(controlClasses, 'appearance-none pe-8 text-xs', className)}
        {...props}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      <CaretDownIcon aria-hidden size={14} className="pointer-events-none absolute end-2.5 top-1/2 -translate-y-1/2 text-muted" />
    </div>
  );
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
      className={cn('size-5 cursor-pointer accent-primary disabled:cursor-not-allowed', className)}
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
        className={cn(
          'relative inline-flex h-7 w-12 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent',
          'transition-colors duration-(--duration-control) ease-(--ease-reveal) disabled:cursor-not-allowed disabled:opacity-55',
          checked ? 'bg-primary' : 'bg-border',
        )}
      >
        <span
          aria-hidden
          className={cn(
            'size-6 rounded-full bg-surface shadow-overlay transition-transform duration-(--duration-control) ease-(--ease-reveal)',
            checked ? '-translate-x-5' : 'translate-x-0',
          )}
        />
      </button>
    </div>
  );
}
