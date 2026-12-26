'use client';

import { createContext, useCallback, useContext, useLayoutEffect, useRef, useState, useId, type ComponentProps, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Button } from './button';
import { cn } from '@/lib/cn';

const ToolbarContext = createContext<{ target: HTMLDivElement | null; fallbackTarget: HTMLDivElement | null; registerFallback: (id: string, target: HTMLDivElement | null) => void; register: (id: string, target: HTMLDivElement | null) => void; localFiltered: boolean; setLocalFiltered: (filtered: boolean) => void } | null>(null);

// A scope contains a single list and its exchange actions. Keep the actions
// available during loading and empty states, then attach them to its toolbar.
export function TableToolbarScope({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<HTMLDivElement | null>(null);
  const [localFiltered, setLocalFiltered] = useState(false);
  const [fallbackTarget, setFallbackTarget] = useState<HTMLDivElement | null>(null);
  const fallbacks = useRef(new Map<string, HTMLDivElement>());
  const registerFallback = useCallback((id: string, element: HTMLDivElement | null) => {
    if (element) fallbacks.current.set(id, element); else fallbacks.current.delete(id);
    setFallbackTarget(fallbacks.current.values().next().value ?? null);
  }, []);
  const slots = useRef(new Map<string, HTMLDivElement>());
  const register = useCallback((id: string, element: HTMLDivElement | null) => {
    if (element) slots.current.set(id, element); else slots.current.delete(id);
    setTarget(slots.current.values().next().value ?? null);
  }, []);
  return <ToolbarContext.Provider value={{ target, fallbackTarget, registerFallback, register, localFiltered, setLocalFiltered }}>{children}</ToolbarContext.Provider>;
}

export function useTableExchangeScope() {
  return useContext(ToolbarContext);
}

export function TableExchange({ children }: { children: ReactNode }) {
  const scope = useContext(ToolbarContext);
  const fallback = useRef<HTMLDivElement | null>(null);
  const id = useId();
  const registerFallback = scope?.registerFallback;
  const attachFallback = useCallback((element: HTMLDivElement | null) => {
    fallback.current = element;
    registerFallback?.(id, element);
  }, [id, registerFallback]);
  const [host, setHost] = useState<HTMLDivElement | null>(null);
  const attach = useCallback((element: HTMLDivElement | null) => {
    if (!element) return;
    const container = document.createElement('div');
    container.className = 'contents';
    setHost(container);
  }, []);
  useLayoutEffect(() => {
    if (!host) return;
    const destination = scope?.target ?? scope?.fallbackTarget ?? fallback.current;
    destination?.appendChild(host);
    return () => host.remove();
  }, [host, scope?.target, scope?.fallbackTarget]);
  return <div ref={attachFallback} className={cn('inline-flex w-fit max-w-full self-start flex-wrap items-center rounded-control border border-border bg-surface not-has-[button,a]:hidden', scope?.target && 'hidden')}>
    <div ref={attach} className="contents"/>
    {host ? createPortal(children, host) : children}
  </div>;
}

export function TableExchangeSlot() {
  const register = useContext(ToolbarContext)?.register;
  const id = useId();
  const attach = useCallback((element: HTMLDivElement | null) => register?.(id, element), [id, register]);
  return register ? <div ref={attach} className="contents"/> : null;
}

export function CompactToolButton({ className, ...props }: ComponentProps<typeof TableToolButton>) {
  return <TableToolButton {...props} className={cn('min-h-8 min-w-8 max-sm:min-h-11 max-sm:min-w-11', className)} />;
}

export function TableToolButton({ label, className, onPointerEnter, onPointerLeave, onFocus, onBlur, onClick, onPointerDown, onPointerMove, ...props }: ComponentProps<typeof Button> & { label: string }) {
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);
  const tooltipId = useId();
  function show(element: HTMLButtonElement) {
    const rect = element.getBoundingClientRect();
    setPosition({ top: rect.bottom + 5, left: Math.max(100, Math.min(window.innerWidth - 100, rect.left + rect.width / 2)) });
  }
  return <>
    <Button variant="ghost" aria-label={label} aria-describedby={position ? tooltipId : undefined} className={cn('px-0 text-muted hover:text-primary aria-pressed:bg-primary-soft aria-pressed:text-primary', className)} {...props}
      onPointerEnter={event => { if (!onPointerMove && event.pointerType === 'mouse') show(event.currentTarget); onPointerEnter?.(event); }}
      onPointerMove={event => {
        if (onPointerMove && !position && event.pointerType === 'mouse' && !event.buttons) show(event.currentTarget);
        onPointerMove?.(event);
      }}
      onPointerLeave={event => { setPosition(null); onPointerLeave?.(event); }}
      onPointerDown={event => { setPosition(null); onPointerDown?.(event); }}
      onFocus={event => { if (event.currentTarget.matches(':focus-visible')) show(event.currentTarget); onFocus?.(event); }}
      onBlur={event => { setPosition(null); onBlur?.(event); }}
      onClick={event => { setPosition(null); onClick?.(event); }} />
    {position && createPortal(<span id={tooltipId} role="tooltip" className="pointer-events-none fixed z-[80] max-w-48 motion-safe:animate-content-reveal -translate-x-1/2 rounded-control bg-foreground px-2 py-1 text-center text-xs text-surface shadow-overlay" style={position}>{label}</span>, document.body)}
  </>;
}

export function TableToolGroup({ children }: { children: ReactNode }) {
  return <div role="group" aria-label="ابزار‌های جدول" className="inline-flex shrink-0 flex-wrap items-center rounded-control border border-border bg-surface empty:hidden">{children}</div>;
}
