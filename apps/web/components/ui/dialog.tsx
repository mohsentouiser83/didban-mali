'use client';

import { XIcon } from '@phosphor-icons/react/dist/csr/X';
import { useEffect, useId, useLayoutEffect, useRef, type MouseEvent, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { Button } from './button';
import { afterOverlayMotion, OverlayPresence, useOverlayPresence } from './overlay-presence';

export { OverlayPresence as DialogPresence } from './overlay-presence';

// design.md Overlays. The native modal dialog traps focus and closes on Escape.
// Focus returns to the element that opened it. Only the topmost dialog closes.
// Mark the control that should receive initial focus with `data-initial-focus`
// (React's autoFocus runs before showModal and would lose the opener).
const FOCUSABLE = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled])';

function isBackdropEvent(event: MouseEvent<HTMLDialogElement>) {
  if (event.target !== event.currentTarget) return false;
  const { top, right, bottom, left } = event.currentTarget.getBoundingClientRect();
  return event.clientX < left || event.clientX >= right || event.clientY < top || event.clientY >= bottom;
}


type DialogProps = {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  icon?: ReactNode;
  headerActions?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  size?: 'md' | 'lg';
  placement?: 'center' | 'end' | 'start';
  returnFocusFallback?: () => HTMLElement | null;
};

export function Dialog({ open, ...props }: DialogProps) {
  return <OverlayPresence>{open && <DialogPanel {...props} />}</OverlayPresence>;
}

function DialogPanel({
  onClose,
  title,
  description,
  icon,
  headerActions,
  children,
  footer,
  size = 'md',
  placement = 'center',
  returnFocusFallback,
}: Omit<DialogProps, 'open'>) {
  const isDrawer = placement !== 'center';
  const presence = useOverlayPresence();
  const visible = !presence.exiting;
  const ref = useRef<HTMLDialogElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const pressedBackdrop = useRef(false);
  const titleId = useId();
  const descriptionId = useId();

  useLayoutEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (visible && !dialog.open) {
      returnFocus.current = document.activeElement as HTMLElement | null;
      dialog.showModal();
      const body = dialog.querySelector<HTMLElement>('[data-dialog-body]');
      const target =
        dialog.querySelector<HTMLElement>('[data-initial-focus]') ??
        body?.querySelector<HTMLElement>(FOCUSABLE) ??
        dialog.querySelector<HTMLElement>(FOCUSABLE);
      target?.focus();
    } else if (!visible && dialog.open) {
      return afterOverlayMotion(dialog, () => {
        dialog.close();
        presence.onExited();
      });
    }
  }, [visible, presence]);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const handleClose = () => {
      if (dialog.open) return;
      const target = returnFocus.current;
      returnFocus.current = null;
      if (target && document.contains(target)) target.focus();
      else returnFocusFallback?.()?.focus();
    };
    dialog.addEventListener('close', handleClose);
    return () => {
      dialog.removeEventListener('close', handleClose);
      // A conditionally rendered dialog unmounts while open and never fires
      // `close`. During a development effect remount the dialog stays in the
      // DOM, so keep its original opener until it really closes or unmounts.
      const target = returnFocus.current;
      if (target) {
        window.setTimeout(() => {
          if (!dialog.isConnected) {
            if (document.contains(target)) target.focus();
            else returnFocusFallback?.()?.focus();
          }
        }, 0);
      }
    };
  }, [returnFocusFallback]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-describedby={description ? descriptionId : undefined}
      onPointerDown={(event) => {
        pressedBackdrop.current = visible && event.button === 0 && isBackdropEvent(event);
      }}
      onPointerCancel={() => { pressedBackdrop.current = false; }}
      onClick={(event) => {
        // Native dialog backdrop clicks target the dialog itself. Require the
        // gesture to start outside too, so dragging from a field cannot dismiss it.
        const dismiss = visible && pressedBackdrop.current && isBackdropEvent(event);
        pressedBackdrop.current = false;
        if (dismiss) {
          event.stopPropagation();
          onClose();
        }
      }}
      onCancel={(event) => {
        event.preventDefault();
        if (visible) onClose();
      }}
      onKeyDown={(event) => {
        if (event.key !== 'Escape') return;
        // Handle Escape here so only this (topmost) dialog closes, once.
        event.preventDefault();
        event.stopPropagation();
        if (visible) onClose();
      }}
      className={cn(
        'overflow-hidden border border-border bg-surface p-0 text-foreground shadow-overlay',
        'backdrop:bg-foreground/30',
        visible ? 'open:backdrop:animate-backdrop-reveal' : 'open:backdrop:animate-backdrop-close',
        placement === 'center' && (visible ? 'open:animate-dialog-reveal' : 'open:animate-dialog-close'),
        placement === 'end' && (visible ? 'open:animate-drawer-end' : 'open:animate-drawer-end-close'),
        placement === 'start' && (visible ? 'open:animate-drawer-start' : 'open:animate-drawer-start-close'),
        isDrawer
          ? 'my-0 h-dvh max-h-dvh w-full max-w-none'
          : 'm-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] rounded-summary',
        placement === 'end' && 'me-0 ms-auto rounded-s-panel md:w-[640px] lg:w-[clamp(640px,52vw,800px)]',
        placement === 'start' && 'ms-0 me-auto w-[min(100%,320px)] rounded-e-panel',
        placement === 'center' && (size === 'md' ? 'max-w-lg' : 'max-w-2xl'),
      )}
    >
      <div inert={!visible} className={cn(
        'flex flex-col',
        isDrawer ? 'h-full' : 'max-h-[calc(100dvh-2rem)]',
      )}>
        <header className={cn(
          'flex items-start justify-between gap-3 border-b border-border px-4 py-4 md:px-5',
          headerActions && 'flex-wrap items-center',
        )}>
          <div className={cn('min-w-0', headerActions && 'flex-1 wrap-anywhere sm:min-w-36')}>
            <h2 id={titleId} className="flex items-center gap-2 text-xl font-semibold leading-snug">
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
          <Button variant="ghost" aria-label="بستن" onClick={onClose} className={cn('px-0', headerActions && 'sm:order-last')} icon={<XIcon size={18} aria-hidden />}>
            <span className="sr-only">بستن</span>
          </Button>
          {headerActions && <div className="flex max-w-full flex-wrap gap-2 max-sm:w-full">
            {headerActions}
          </div>}
        </header>
        <div data-dialog-body className="min-h-0 flex-1 overflow-y-auto px-4 py-4 md:px-5">
          {children}
        </div>
        {footer ? <footer className="flex flex-wrap justify-end gap-2 border-t border-border px-4 py-4 md:px-5">{footer}</footer> : null}
      </div>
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
  confirmDisabled,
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
  confirmDisabled?: boolean;
  error?: ReactNode;
}) {
  return (
    <Dialog
      open={open}
      onClose={busy ? () => undefined : onCancel}
      title={title}
      footer={
        <>
          <Button variant="cancel" onClick={onCancel} disabled={busy} data-initial-focus>
            انصراف
          </Button>
          <Button variant={destructive ? 'destructive' : 'primary'} onClick={onConfirm} disabled={confirmDisabled} busy={busy} busyLabel={busyLabel}>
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
