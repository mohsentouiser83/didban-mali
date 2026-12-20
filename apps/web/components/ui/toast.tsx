'use client';

import { CheckCircleIcon } from '@phosphor-icons/react/dist/csr/CheckCircle';
import { InfoIcon } from '@phosphor-icons/react/dist/csr/Info';
import { WarningCircleIcon } from '@phosphor-icons/react/dist/csr/WarningCircle';
import { XIcon } from '@phosphor-icons/react/dist/csr/X';
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

// design.md Server Action Notifications: one shared pattern; success is shown
// only after server confirmation. Errors stay visible until dismissed.

type ToastTone = 'success' | 'error' | 'info';
type ToastItem = { id: number; tone: ToastTone; message: string; closing?: boolean };

const ToastContext = createContext<((tone: ToastTone, message: string) => void) | null>(null);

const icons = { success: CheckCircleIcon, error: WarningCircleIcon, info: InfoIcon } as const;
const tones: Record<ToastTone, string> = {
  success: 'text-success',
  error: 'text-danger',
  info: 'text-primary',
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);

  const dismiss = useCallback((id: number) => setItems(current => current.map(item => item.id === id ? { ...item, closing: true } : item)), []);
  const remove = useCallback((id: number) => setItems(current => current.filter(item => item.id !== id)), []);

  const notify = useCallback(
    (tone: ToastTone, message: string) => {
      const id = next.current++;
      setItems((current) => [...current.slice(-2), { id, tone, message }]);
      if (tone !== 'error') window.setTimeout(() => dismiss(id), 6000);
    },
    [dismiss],
  );

  const value = useMemo(() => notify, [notify]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed start-0 top-4 z-50 flex w-full max-w-md flex-col items-start gap-2 px-4 md:top-6">
        <div role="status" aria-live="polite" className="contents">
          {items
            .filter((item) => item.tone !== 'error')
            .map((item) => (
              <ToastCard key={item.id} item={item} onDismiss={dismiss} onExited={remove} />
            ))}
        </div>
        <div role="alert" className="contents">
          {items
            .filter((item) => item.tone === 'error')
            .map((item) => (
              <ToastCard key={item.id} item={item} onDismiss={dismiss} onExited={remove} />
            ))}
        </div>
      </div>
    </ToastContext.Provider>
  );
}

function ToastCard({ item, onDismiss, onExited }: { item: ToastItem; onDismiss: (id: number) => void; onExited: (id: number) => void }) {
  const Icon = icons[item.tone];
  return (
    <div inert={item.closing} onAnimationEnd={event => {
      if (event.target === event.currentTarget && item.closing) onExited(item.id);
    }} className={cn('flex w-full max-w-md items-center gap-3 rounded-control border border-border bg-surface py-2 ps-4 pe-2 shadow-overlay', item.closing ? 'pointer-events-none animate-content-close' : 'pointer-events-auto animate-content-reveal')}>
      <Icon aria-hidden size={20} weight="duotone" className={cn('shrink-0', tones[item.tone])} />
      <p className="min-w-0 flex-1 text-sm leading-6">{item.message}</p>
      <button
        type="button"
        aria-label="بستن اعلان"
        onClick={() => onDismiss(item.id)}
        className="inline-flex size-11 shrink-0 items-center justify-center rounded-control text-muted transition-colors motion-control hover:bg-canvas hover:text-foreground"
      >
        <XIcon aria-hidden size={16} />
      </button>
    </div>
  );
}

export function useToast() {
  const notify = useContext(ToastContext);
  if (!notify) throw new Error('useToast must be used inside ToastProvider');
  return useMemo(
    () => ({
      success: (message: string) => notify('success', message),
      error: (message: string) => notify('error', message),
      info: (message: string) => notify('info', message),
    }),
    [notify],
  );
}
