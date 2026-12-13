'use client';

import { XIcon } from '@phosphor-icons/react';
import { useEffect, useId, useRef, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { Button } from './button';

// design.md Overlays. The native modal dialog traps focus and closes on Escape.
// Focus returns to the element that opened it. Only the topmost dialog closes.
// Mark the control that should receive initial focus with `data-initial-focus`
// (React's autoFocus runs before showModal and would lose the opener).
const FOCUSABLE = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled])';
export function Dialog({
  open,
  onClose,
  title,
  description,
  icon,
  children,
  footer,
  size = 'md',
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  icon?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  size?: 'md' | 'lg';
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      returnFocus.current = document.activeElement as HTMLElement | null;
      dialog.showModal();
      const body = dialog.querySelector<HTMLElement>('[data-dialog-body]');
      const target =
        dialog.querySelector<HTMLElement>('[data-initial-focus]') ??
        body?.querySelector<HTMLElement>(FOCUSABLE) ??
        dialog.querySelector<HTMLElement>(FOCUSABLE);
      target?.focus();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const handleClose = () => {
      const target = returnFocus.current;
      returnFocus.current = null;
      if (target && document.contains(target)) target.focus();
    };
    dialog.addEventListener('close', handleClose);
    return () => {
      dialog.removeEventListener('close', handleClose);
      // A conditionally rendered dialog unmounts while open and never fires
      // `close`; restore focus to its opener once it has left the DOM.
      const target = returnFocus.current;
      returnFocus.current = null;
      if (target) {
        window.setTimeout(() => {
          if (document.contains(target)) target.focus();
        }, 0);
      }
    };
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-describedby={description ? descriptionId : undefined}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onKeyDown={(event) => {
        if (event.key !== 'Escape') return;
        // Handle Escape here so only this (topmost) dialog closes, once.
        event.preventDefault();
        event.stopPropagation();
        onClose();
      }}
      className={cn(
        'm-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] overflow-hidden rounded-summary border border-border bg-surface p-0 text-foreground shadow-overlay',
        'backdrop:bg-foreground/30 open:animate-dialog-reveal',
        size === 'md' ? 'max-w-lg' : 'max-w-2xl',
      )}
    >
      {open ? (
        <div className="flex max-h-[calc(100dvh-2rem)] flex-col">
          <header className="flex items-start justify-between gap-3 px-5 pt-5 md:px-7 md:pt-7">
            <div className="min-w-0">
              <h2 id={titleId} className="flex items-center gap-2 text-xl font-medium leading-snug">
                {icon ? (
                  <span aria-hidden className="text-primary">
                    {icon}
                  </span>
                ) : null}
                {title}
              </h2>
              {description ? (
                <div id={descriptionId} className="mt-1 text-sm text-muted">
                  {description}
                </div>
              ) : null}
            </div>
            <Button variant="secondary" aria-label="بستن" onClick={onClose} className="px-0" icon={<XIcon size={18} aria-hidden />}>
              <span className="sr-only">بستن</span>
            </Button>
          </header>
          <div data-dialog-body className="min-h-0 flex-1 overflow-y-auto px-5 py-5 md:px-7">
            {children}
          </div>
          {footer ? <footer className="flex flex-wrap justify-end gap-2 border-t border-border px-5 py-4 md:px-7">{footer}</footer> : null}
        </div>
      ) : null}
    </dialog>
  );
}

// Sensitive confirmation. The action is named in the title and the confirm
// button; initial focus is on the safe option.
export function ConfirmDialog({
  open,
  onCancel,
  onConfirm,
  title,
  description,
  confirmLabel,
  busy,
  busyLabel = 'در حال انجام',
  destructive,
  error,
}: {
  open: boolean;
  onCancel: () => void;
  onConfirm: () => void;
  title: string;
  description: ReactNode;
  confirmLabel: string;
  busy?: boolean;
  busyLabel?: string;
  destructive?: boolean;
  error?: ReactNode;
}) {
  return (
    <Dialog
      open={open}
      onClose={busy ? () => undefined : onCancel}
      title={title}
      footer={
        <>
          <Button variant="secondary" onClick={onCancel} disabled={busy} data-initial-focus>
            انصراف
          </Button>
          <Button variant={destructive ? 'destructive' : 'primary'} onClick={onConfirm} busy={busy} busyLabel={busyLabel}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm leading-7">
        {description}
        {error ? (
          <p role="alert" className="rounded-control bg-danger-soft px-3 py-2 text-danger">
            {error}
          </p>
        ) : null}
      </div>
    </Dialog>
  );
}
