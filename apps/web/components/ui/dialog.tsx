'use client';

import { XIcon } from '@phosphor-icons/react/dist/csr/X';
import { createContext, isValidElement, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { Button } from './button';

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

const noop = () => {};
const DialogPresenceContext = createContext({ exiting: false, onExited: noop });

// Keep a conditionally rendered dialog (including its form and record props)
// mounted through its exit. A parent route unmount still removes it immediately.
export function DialogPresence({ children }: { children: ReactNode }) {
  const parent = useContext(DialogPresenceContext);
  const child = isValidElement(children) ? children : null;
  const [retained, setRetained] = useState(child);
  if (child && child !== retained) setRetained(child);

  const exiting = !child && retained !== null;
  const onExited = useCallback(() => setRetained(null), []);
  const context = useMemo(() => ({
    exiting: parent.exiting || exiting,
    onExited: exiting ? onExited : parent.onExited,
  }), [parent, exiting, onExited]);

  // A wrapper that stops rendering a Dialog internally may have no animation
  // to report. Release its retained props even in that case.
  useEffect(() => {
    if (!exiting) return;
    const timer = window.setTimeout(onExited, 1000);
    return () => window.clearTimeout(timer);
  }, [exiting, onExited]);

  return <DialogPresenceContext.Provider value={context}>{child ?? retained}</DialogPresenceContext.Provider>;
}

type DialogProps = {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  icon?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  size?: 'md' | 'lg';
  placement?: 'center' | 'end' | 'start';
};

export function Dialog({ open, ...props }: DialogProps) {
  return <DialogPresence>{open && <DialogPanel {...props} />}</DialogPresence>;
}

function DialogPanel({
  onClose,
  title,
  description,
  icon,
  children,
  footer,
  size = 'md',
  placement = 'center',
}: Omit<DialogProps, 'open'>) {
  const isDrawer = placement !== 'center';
  const presence = useContext(DialogPresenceContext);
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
      let cancelled = false;
      const finish = () => {
        if (cancelled) return;
        dialog.close();
        presence.onExited();
      };
      const animations = dialog.getAnimations();
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || !animations.length) {
        finish();
      } else {
        void Promise.allSettled(animations.map(animation => animation.finished)).then(finish);
      }
      return () => { cancelled = true; };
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
          if (!dialog.isConnected && document.contains(target)) target.focus();
        }, 0);
      }
    };
  }, []);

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
        !visible && 'open:backdrop:animate-backdrop-close',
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
        <header className="flex items-start justify-between gap-3 border-b border-border px-4 py-4 md:px-5">
          <div className="min-w-0">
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
          <Button variant="ghost" aria-label="بستن" onClick={onClose} className="px-0" icon={<XIcon size={18} aria-hidden />}>
            <span className="sr-only">بستن</span>
          </Button>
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
          <Button variant="secondary" onClick={onCancel} disabled={busy} data-initial-focus>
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
