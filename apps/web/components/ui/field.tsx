import { MagnifierIcon as MagnifyingGlassIcon } from '@solar-icons/react/linear/magnifier';
import type { InputHTMLAttributes, ReactNode, Ref, TextareaHTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

import { FileInput } from './file-input';
import { JalaliDatePicker } from './jalali-date-picker';

// design.md Fields and Icons: persistent label, red asterisk for required
// fields, a meaningful icon, and a specific error below the control that is
// associated with it for assistive technology.

export const controlClasses =
  'block min-h-11 w-full rounded-control border border-input-border bg-white px-3 text-sm text-foreground ' +
  'motion-safe:transition-[background-color,border-color,box-shadow,color,opacity] motion-control ' +
  'motion-safe:active:duration-(--duration-press) placeholder:text-muted ' +
  'enabled:hover:border-primary focus:border-primary aria-expanded:border-primary ' +
  'disabled:cursor-not-allowed disabled:border-border disabled:bg-canvas disabled:text-muted ' +
  'aria-invalid:bg-danger-soft aria-invalid:border-danger aria-invalid:focus-visible:outline-danger';

export function ControlLabel({
  htmlFor,
  icon,
  required,
  children,
}: {
  htmlFor: string;
  icon?: ReactNode;
  required?: boolean;
  children: ReactNode;
}) {
  return (
    <label htmlFor={htmlFor} className="flex items-center gap-1.5 text-sm font-medium text-foreground motion-surface">
      {icon ? (
        <span aria-hidden className="text-primary">
          {icon}
        </span>
      ) : null}
      {children}
      {required ? (
        <>
          <span aria-hidden className="text-danger">
            *
          </span>
          <span className="sr-only">(الزامی)</span>
        </>
      ) : null}
    </label>
  );
}

export function DetailField({ label, icon, children, className }: {
  label: string;
  icon: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn('min-h-16 min-w-0 text-sm motion-surface', className)}>
      <dt className="flex min-h-6 items-center gap-1.5 text-muted">
        <span aria-hidden className="shrink-0 text-primary">{icon}</span>
        {label}
      </dt>
      <dd className="mt-1 wrap-anywhere leading-6">{children}</dd>
    </div>
  );
}

export function FieldError({ id, children }: { id: string; children?: ReactNode }) {
  if (!children) return null;
  return (
    <p id={id} className="text-sm leading-6 text-danger motion-safe:animate-content-reveal">
      {children}
    </p>
  );
}

export function fieldIds(id: string) {
  return { error: `${id}-error`, hint: `${id}-hint` };
}

type TextFieldProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'id'> & {
  id: string;
  label: string;
  icon?: ReactNode;
  error?: string | null;
  hint?: string;
  ltr?: boolean;
  calendar?: boolean;
  ref?: Ref<HTMLInputElement>;
};

export function TextField({ id, label, icon, error, hint, required, ltr, calendar, className, ref, ...props }: TextFieldProps) {
  const ids = fieldIds(id);
  const describedBy = [error ? ids.error : null, hint ? ids.hint : null].filter(Boolean).join(' ') || undefined;
  return (
    <div className="flex flex-col gap-2">
      <ControlLabel htmlFor={id} icon={icon} required={required}>
        {label}
      </ControlLabel>
      <div className="relative">
        <input
          ref={ref}
          id={id}
          required={required}
          aria-required={required || undefined}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          dir={ltr || calendar ? 'ltr' : undefined}
          className={cn(controlClasses, (ltr || calendar) && 'text-start font-mono', calendar && 'ps-12', props.type === 'number' && 'appearance-none [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none', className)}
          {...props}
        />
        {calendar ? <JalaliDatePicker inputId={id} label={label} disabled={props.disabled || props.readOnly} /> : null}
      </div>
      {hint ? (
        <p id={ids.hint} className="text-xs text-muted">
          {hint}
        </p>
      ) : null}
      <FieldError id={ids.error}>{error}</FieldError>
    </div>
  );
}

// Shared search input for short filters and searchable selectors.
export function SearchInput({ label, className, ref, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string; ref?: Ref<HTMLInputElement> }) {
  return (
    <div className="relative min-w-0">
      <MagnifyingGlassIcon aria-hidden size={18} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-muted" />
      <input ref={ref} type="search" aria-label={label} className={cn(controlClasses, 'ps-10', className)} {...props} />
    </div>
  );
}

type TextAreaFieldProps = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, 'id'> & {
  visuallyHiddenLabel?: boolean;
  id: string;
  label: string;
  icon?: ReactNode;
  error?: string | null;
  hint?: string;
  ref?: Ref<HTMLTextAreaElement>;
};

export function TextAreaField({ id, label, icon, error, hint, required, className, ref, rows = 3, visuallyHiddenLabel, ...props }: TextAreaFieldProps) {
  const ids = fieldIds(id);
  const describedBy = [error ? ids.error : null, hint ? ids.hint : null].filter(Boolean).join(' ') || undefined;
  return (
    <div className="flex flex-col gap-2">
      {visuallyHiddenLabel ? <label className="sr-only" htmlFor={id}>{label}</label> :
        <ControlLabel htmlFor={id} icon={icon} required={required}>{label}</ControlLabel>}
      <textarea
        ref={ref}
        id={id}
        rows={rows}
        required={required}
        aria-required={required || undefined}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={cn(controlClasses, 'resize-y py-2.5 leading-6', className)}
        {...props}
      />
      {hint ? (
        <p id={ids.hint} className="text-xs text-muted">
          {hint}
        </p>
      ) : null}
      <FieldError id={ids.error}>{error}</FieldError>
    </div>
  );
}

type FileFieldProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'id' | 'type' | 'value'> & {
  id: string;
  label: string;
  icon?: ReactNode;
  error?: string | null;
  hint?: string;
  ref?: Ref<HTMLInputElement>;
};

// The file input keeps platform file selection while the visible field uses the shared theme.
export function FileField({ id, label, icon, error, hint, required, className, ref, ...props }: FileFieldProps) {
  const ids = fieldIds(id);
  const describedBy = [error ? ids.error : null, hint ? ids.hint : null].filter(Boolean).join(' ') || undefined;
  return (
    <div className="flex flex-col gap-2">
      <ControlLabel htmlFor={id} icon={icon} required={required}>
        {label}
      </ControlLabel>
      <FileInput ref={ref} id={id} required={required} aria-required={required || undefined}
        aria-invalid={error ? true : undefined} aria-describedby={describedBy}
        className={cn(controlClasses, className)} {...props} />
      {hint ? (
        <p id={ids.hint} className="text-xs text-muted">
          {hint}
        </p>
      ) : null}
      <FieldError id={ids.error}>{error}</FieldError>
    </div>
  );
}

// A form-wide message near the submit action, e.g. a version conflict.
export function FormMessage({ children, tone = 'danger' }: { children?: ReactNode; tone?: 'danger' | 'warning' }) {
  if (!children) return null;
  return (
    <p
      role="alert"
      className={cn(
        'rounded-control px-3 py-2 text-sm leading-6 motion-safe:animate-content-reveal',
        tone === 'danger' ? 'bg-danger-soft text-danger' : 'bg-warning-soft text-warning',
      )}
    >
      {children}
    </p>
  );
}
