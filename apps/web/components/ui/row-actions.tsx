'use client';

import { DotsThreeIcon } from '@phosphor-icons/react/dist/csr/DotsThree';
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { buttonClasses } from './button';

// design.md Table Row Actions. One horizontal ellipsis menu per row. The menu
// is fixed-positioned so a horizontally scrolling table does not clip it; it is
// anchored to the trigger's inline-end edge and kept inside the viewport.
// Arrow keys, Home, and End move between items; Escape closes and returns
// focus to the trigger. Selecting an item returns focus to the trigger first,
// so a dialog opened by the item restores focus there when it closes.

export type RowAction = {
  id: string;
  label: string;
  icon?: ReactNode;
  onSelect: () => void;
  destructive?: boolean;
  disabled?: boolean;
};

const GAP = 4;
const EDGE = 8;

export function RowActions({ label, actions }: { label: string; actions: RowAction[] }) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const menuId = useId();

  const close = useCallback((restoreFocus: boolean) => {
    setOpen(false);
    setPosition(null);
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  const place = useCallback(() => {
    const trigger = triggerRef.current;
    const menu = menuRef.current;
    if (!trigger || !menu) return;
    const anchor = trigger.getBoundingClientRect();
    const size = menu.getBoundingClientRect();
    const rtl = getComputedStyle(trigger).direction === 'rtl';
    const preferredLeft = rtl ? anchor.left : anchor.right - size.width;
    const left = Math.min(Math.max(preferredLeft, EDGE), window.innerWidth - size.width - EDGE);
    const below = anchor.bottom + GAP;
    const top =
      below + size.height > window.innerHeight - EDGE ? Math.max(anchor.top - GAP - size.height, EDGE) : below;
    setPosition({ top, left });
  }, []);

  useLayoutEffect(() => {
    if (!open) return;
    place();
  }, [open, place]);

  const menuVisible = position !== null;
  useLayoutEffect(() => {
    if (!menuVisible) return;
    menuRef.current?.querySelector<HTMLElement>('[role="menuitem"]:not([disabled])')?.focus();
  }, [menuVisible]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (menuRef.current?.contains(target) || triggerRef.current?.contains(target)) return;
      close(false);
    };
    const onResize = () => close(false);
    document.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('scroll', place, true);
    window.addEventListener('resize', onResize);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('scroll', place, true);
      window.removeEventListener('resize', onResize);
    };
  }, [open, place, close]);

  function onMenuKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const items = Array.from(menuRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]:not([disabled])') ?? []);
    const index = items.indexOf(document.activeElement as HTMLElement);
    const move = (next: number) => {
      event.preventDefault();
      items[(next + items.length) % items.length]?.focus();
    };
    if (event.key === 'ArrowDown') move(index + 1);
    else if (event.key === 'ArrowUp') move(index - 1);
    else if (event.key === 'Home') move(0);
    else if (event.key === 'End') move(items.length - 1);
    else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    } else if (event.key === 'Tab') close(false);
  }

  if (!actions.length) return null;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        className={buttonClasses('secondary', 'px-0')}
        onClick={() => (open ? close(false) : setOpen(true))}
        onKeyDown={(event) => {
          if (!open && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
            event.preventDefault();
            setOpen(true);
          }
        }}
      >
        <DotsThreeIcon size={20} weight="bold" aria-hidden />
      </button>
      {open ? (
        <div
          ref={menuRef}
          id={menuId}
          role="menu"
          aria-label={label}
          onKeyDown={onMenuKeyDown}
          // Inline style is required: the menu is positioned from the trigger's measured
          // viewport coordinates, which Tailwind classes cannot express at build time.
          style={{ top: position?.top ?? 0, left: position?.left ?? 0, visibility: position ? 'visible' : 'hidden' }}
          className="fixed z-50 flex min-w-48 flex-col gap-0.5 rounded-panel border border-border bg-surface p-1.5 text-foreground shadow-overlay animate-dialog-reveal"
        >
          {actions.map((action) => (
            <button
              key={action.id}
              type="button"
              role="menuitem"
              tabIndex={-1}
              disabled={action.disabled}
              onClick={() => {
                close(true);
                action.onSelect();
              }}
              className={cn(
                'flex min-h-11 w-full items-center gap-2.5 rounded-control px-3 text-start text-sm',
                'transition-colors duration-(--duration-control) ease-(--ease-reveal)',
                'hover:bg-primary-soft focus-visible:bg-primary-soft disabled:cursor-not-allowed disabled:opacity-55',
                action.destructive ? 'text-danger hover:bg-danger-soft focus-visible:bg-danger-soft' : null,
              )}
            >
              {action.icon ? (
                <span
                  aria-hidden
                  className={cn(
                    'flex size-7 shrink-0 items-center justify-center rounded-control',
                    action.destructive ? 'bg-danger-soft text-danger' : 'bg-primary-soft text-primary',
                  )}
                >
                  {action.icon}
                </span>
              ) : null}
              <span>{action.label}</span>
            </button>
          ))}
        </div>
      ) : null}
    </>
  );
}
