'use client';

import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { RefreshIcon as ArrowClockwiseIcon } from '@solar-icons/react/linear/refresh';
import { SquareShareLineIcon as ArrowSquareOutIcon } from '@solar-icons/react/linear/square-share-line';
import { TransferHorizontalIcon as ArrowsLeftRightIcon } from '@solar-icons/react/linear/transfer-horizontal';
import { CheckCircleIcon } from '@solar-icons/react/linear/check-circle';
import { LoaderIcon as CircleNotchIcon } from '@solar-icons/react/linear/loader';
import { ClipboardTextIcon } from '@solar-icons/react/linear/clipboard-text';
import { HistoryIcon as ClockCounterClockwiseIcon } from '@solar-icons/react/linear/history';
import { MenuDotsIcon as DotsThreeIcon } from '@solar-icons/react/bold/menu-dots';
import { EyeIcon } from '@solar-icons/react/linear/eye';
import { LockUnlockedIcon as LockOpenIcon } from '@solar-icons/react/linear/lock-unlocked';
import { MagnifierIcon as MagnifyingGlassIcon } from '@solar-icons/react/linear/magnifier';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { CloseCircleIcon as XCircleIcon } from '@solar-icons/react/linear/close-circle';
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
  destructive?: boolean;
  disabled?: boolean;
  busy?: boolean;
} & ({ onSelect: () => void; href?: never } | { href: string; onSelect?: never });

const actionIcons = {
  view: EyeIcon, details: EyeIcon, history: ClockCounterClockwiseIcon,
  review: MagnifyingGlassIcon, edit: PencilSimpleIcon, approve: CheckCircleIcon,
  retry: ArrowClockwiseIcon, reopen: LockOpenIcon, release: LockOpenIcon,
  revoke: XCircleIcon, stop: XCircleIcon, void: XCircleIcon,
  'create-request': PlusIcon, 'create-conditional-request': PlusIcon, payment: PlusIcon,
  'finance-work': ClipboardTextIcon, compare: ArrowsLeftRightIcon,
  'current-evidence': EyeIcon, 'comparison-evidence': EyeIcon,
};

function defaultActionIcon(action: RowAction) {
  const Icon = actionIcons[action.id as keyof typeof actionIcons]
    ?? (action.destructive ? XCircleIcon : action.href ? ArrowSquareOutIcon : EyeIcon);
  return <Icon size={16} />;
}

const GAP = 4;
const EDGE = 8;

export function RowActions({ label, actions, triggerId, trigger }: {
  label: string;
  actions: RowAction[];
  triggerId?: string;
  trigger?: ReactNode;
}) {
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
    menu.dataset.placement = upward ? 'above' : 'below';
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
        id={triggerId}
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        disabled={actions.every(action => action.disabled || action.busy)}
        aria-busy={actions.some(action => action.busy) || undefined}
        className={trigger ? buttonClasses('secondary', 'gap-1.5 whitespace-nowrap px-2 focus-visible:outline-surface')
          : buttonClasses('ghost', 'size-7 min-h-7 min-w-7 px-0 text-foreground hover:bg-transparent hover:text-primary focus-visible:ring-2 focus-visible:ring-primary max-sm:min-h-11 max-sm:min-w-11 pointer-coarse:min-h-11 pointer-coarse:min-w-11')}
        onClick={() => (open ? close(false) : setOpen(true))}
        onKeyDown={(event) => {
          if (!open && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
            event.preventDefault();
            setOpen(true);
          }
        }}
      >
        {actions.some(action => action.busy) ? <CircleNotchIcon size={16} aria-hidden className="motion-safe:animate-spin" /> : trigger ?? <DotsThreeIcon size={16} aria-hidden />}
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
        {actions.map((action) => {
          const disabled = action.disabled || action.busy;
          const className = cn(
            'flex min-h-11 w-full items-center gap-2.5 rounded-control px-3 text-start text-sm',
            'motion-press disabled:active:scale-100',
            'hover:bg-primary-soft focus-visible:bg-primary-soft disabled:cursor-not-allowed disabled:opacity-55',
            action.destructive ? 'text-danger hover:bg-danger-soft focus-visible:bg-danger-soft' : null,
          );
          const content = <>
            <span aria-hidden className={cn('flex size-7 shrink-0 items-center justify-center rounded-control motion-surface',
              action.destructive ? 'bg-danger-soft text-danger' : 'bg-primary-soft text-primary')}>
              {action.busy ? <CircleNotchIcon size={16} className="motion-safe:animate-spin" /> : action.icon ?? defaultActionIcon(action)}
            </span>
            <span>{action.label}</span>
          </>;
          return action.href && !disabled ? (
            <Link key={action.id} role="menuitem" tabIndex={-1} href={action.href} className={className}
              onClick={() => close(true)}>{content}</Link>
          ) : (
            <button key={action.id} type="button" role="menuitem" tabIndex={-1} disabled={disabled}
              aria-busy={action.busy || undefined} className={className} onClick={() => { close(true); action.onSelect?.(); }}>
              {content}
            </button>
          );
        })}
      </div>
    </>
  );
}
