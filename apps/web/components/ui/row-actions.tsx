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
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const menuId = useId();

  const close = useCallback((restoreFocus: boolean) => {
    setOpen(false);
    const menu = menuRef.current;
    if (menu?.matches(':popover-open')) menu.hidePopover();
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  const place = useCallback(() => {
    const trigger = triggerRef.current;
    const menu = menuRef.current;
    if (!trigger || !menu) return;
    const anchor = trigger.getBoundingClientRect();
    const width = menu.offsetWidth;
    const height = menu.offsetHeight;
    const rtl = getComputedStyle(trigger).direction === 'rtl';
    const preferredLeft = rtl ? anchor.left : anchor.right - width;
    const left = Math.min(Math.max(preferredLeft, EDGE), window.innerWidth - width - EDGE);
    const below = anchor.bottom + GAP;
    const upward = below + height > window.innerHeight - EDGE;
    const top = upward ? Math.max(anchor.top - GAP - height, EDGE) : below;
    const origin = Math.min(Math.max(0, anchor.left + anchor.width / 2 - left), width);
    Object.assign(menu.style, { top: `${top}px`, left: `${left}px`, right: 'auto', bottom: 'auto', transformOrigin: `${origin}px ${upward ? 'bottom' : 'top'}` });
  }, []);

  useLayoutEffect(() => {
    const menu = menuRef.current;
    if (!open || !menu) return;
    menu.showPopover();
    place();
    menu.querySelector<HTMLElement>('[role="menuitem"]:not([disabled])')?.focus();
  }, [open, place]);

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
      <div
        ref={menuRef}
        id={menuId}
        popover="manual"
        inert={!open}
        role="menu"
        aria-label={label}
        onKeyDown={onMenuKeyDown}
        // Inline style is required: the menu is positioned from the trigger's measured
        // viewport coordinates, which Tailwind classes cannot express at build time.
        className="motion-menu fixed m-0 min-w-48 max-h-[calc(100dvh-1rem)] max-w-[calc(100vw-1rem)] flex-col overflow-y-auto gap-0.5 rounded-panel border border-border bg-surface p-1.5 text-foreground shadow-overlay open:flex"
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
              'transition-colors motion-control',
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
    </>
  );
}
