import type { InputHTMLAttributes, ReactNode, Ref, TextareaHTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

// design.md Fields and Icons: persistent label, red asterisk for required
// fields, a meaningful icon, and a specific error below the control that is
// associated with it for assistive technology.

export const controlClasses =
  'block min-h-11 w-full rounded-control border border-transparent bg-field px-3 text-sm text-foreground ' +
  'transition-[background-color,border-color,box-shadow] duration-(--duration-control) ease-(--ease-reveal) ' +
  'placeholder:text-muted hover:bg-field-hover focus:bg-field-focus focus-visible:border-primary ' +
  'disabled:cursor-not-allowed disabled:bg-canvas disabled:text-muted ' +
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
    <label htmlFor={htmlFor} className="flex items-center gap-1.5 text-sm font-medium text-foreground">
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

export function FieldError({ id, children }: { id: string; children?: ReactNode }) {
  if (!children) return null;
  return (
    <p id={id} className="text-sm leading-6 text-danger">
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
  ref?: Ref<HTMLInputElement>;
};

export function TextField({ id, label, icon, error, hint, required, ltr, className, ref, ...props }: TextFieldProps) {
  const ids = fieldIds(id);
  const describedBy = [error ? ids.error : null, hint ? ids.hint : null].filter(Boolean).join(' ') || undefined;
  return (
    <div className="flex flex-col gap-2">
      <ControlLabel htmlFor={id} icon={icon} required={required}>
        {label}
      </ControlLabel>
      <input
        ref={ref}
        id={id}
        required={required}
        aria-required={required || undefined}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        dir={ltr ? 'ltr' : undefined}
        className={cn(controlClasses, ltr && 'text-start font-mono', className)}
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

type TextAreaFieldProps = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, 'id'> & {
  id: string;
  label: string;
  icon?: ReactNode;
  error?: string | null;
  hint?: string;
  ref?: Ref<HTMLTextAreaElement>;
};

export function TextAreaField({ id, label, icon, error, hint, required, className, ref, rows = 3, ...props }: TextAreaFieldProps) {
  const ids = fieldIds(id);
  const describedBy = [error ? ids.error : null, hint ? ids.hint : null].filter(Boolean).join(' ') || undefined;
  return (
    <div className="flex flex-col gap-2">
      <ControlLabel htmlFor={id} icon={icon} required={required}>
        {label}
      </ControlLabel>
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

// The native file input stays inside this primitive so keyboard and assistive
// technology keep the platform behavior; only its button is styled.
export function FileField({ id, label, icon, error, hint, required, className, ref, ...props }: FileFieldProps) {
  const ids = fieldIds(id);
  const describedBy = [error ? ids.error : null, hint ? ids.hint : null].filter(Boolean).join(' ') || undefined;
  return (
    <div className="flex flex-col gap-2">
      <ControlLabel htmlFor={id} icon={icon} required={required}>
        {label}
      </ControlLabel>
      <input
        ref={ref}
        id={id}
        type="file"
        required={required}
        aria-required={required || undefined}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={cn(
          controlClasses,
          'cursor-pointer py-1.5 text-muted file:me-3 file:min-h-8 file:cursor-pointer file:rounded-control file:border file:border-border',
          'file:bg-canvas file:px-3 file:text-sm file:font-medium file:text-foreground hover:file:border-lilac',
          className,
        )}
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

// A form-wide message near the submit action, e.g. a version conflict.
export function FormMessage({ children, tone = 'danger' }: { children?: ReactNode; tone?: 'danger' | 'warning' }) {
  if (!children) return null;
  return (
    <p
      role="alert"
      className={cn(
        'rounded-control px-3 py-2 text-sm leading-6',
        tone === 'danger' ? 'bg-danger-soft text-danger' : 'bg-warning-soft text-warning',
      )}
    >
      {children}
    </p>
  );
}
