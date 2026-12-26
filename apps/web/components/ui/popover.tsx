'use client';

import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from 'react';
import { CloseIcon as XIcon } from '@solar-icons/react/linear/close';
import { Button } from './button';
import { cn } from '@/lib/cn';
import { afterOverlayMotion, useOverlayPresence } from './overlay-presence';

export function Popover({ anchor, title, children, footer, onClose, width = 320, icon, description, className, bodyClassName, align = 'start' }: {
  anchor: HTMLElement | null;
  align?: 'start' | 'end';
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  onClose: () => void;
  width?: number;
  icon?: ReactNode;
  description?: string;
  className?: string;
  bodyClassName?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  const titleId = useId();
  const presence = useOverlayPresence();
  const visible = Boolean(anchor) && !presence.exiting;
  useEffect(() => { closeRef.current = onClose; }, [onClose]);
  useLayoutEffect(() => {
    const popup = ref.current;
    if (!popup || !anchor || !visible) return;
    const position = () => {
      if (!anchor.isConnected) return;
      const rect = anchor.getBoundingClientRect();
      const edge = 8, gap = 5;
      const panelWidth = Math.min(width, window.innerWidth - edge * 2);
      const below = window.innerHeight - rect.bottom - edge - gap;
      const above = rect.top - edge - gap;
      const upward = below < 300 && above > below;
      popup.dataset.placement = upward ? 'above' : 'below';
      const rtl = getComputedStyle(anchor).direction === 'rtl';
      const center = rect.left + rect.width / 2;
      // End alignment puts the panel's inline-end edge under the trigger center.
      const preferredLeft = align === 'end'
        ? rtl ? center : center - panelWidth
        : rtl ? rect.right - panelWidth : rect.left;
      const left = Math.min(Math.max(edge, preferredLeft), window.innerWidth - panelWidth - edge);
      Object.assign(popup.style, {
        right: 'auto', left: `${left}px`,
        transformOrigin: `${Math.min(Math.max(0, center - left), panelWidth)}px ${upward ? 'bottom' : 'top'}`,
        width: `${panelWidth}px`, top: upward ? 'auto' : `${rect.bottom + gap}px`,
        bottom: upward ? `${window.innerHeight - rect.top + gap}px` : 'auto',
        maxHeight: `${Math.max(120, upward ? above : below)}px`,
      });
    };
    const toggle = (event: Event) => {
      if ((event as ToggleEvent).newState === 'closed' && !popup.matches(':popover-open')) closeRef.current();
    };
    position();
    popup.addEventListener('toggle', toggle);
    popup.showPopover();
    (popup.querySelector<HTMLElement>('input:not([type="hidden"]):not([aria-hidden="true"]), [role="combobox"]') ?? popup.querySelector<HTMLElement>('button:not([disabled])'))?.focus({ preventScroll: true });
    window.addEventListener('resize', position);
    window.addEventListener('scroll', position, true);
    return () => {
      popup.removeEventListener('toggle', toggle);
      window.removeEventListener('resize', position);
      window.removeEventListener('scroll', position, true);
      if (popup.matches(':popover-open')) popup.hidePopover();
      if (anchor.isConnected && (!document.activeElement || popup.contains(document.activeElement) || document.activeElement === document.body)) anchor.focus({ preventScroll: true });
    };
  }, [anchor, width, align, visible]);

  useLayoutEffect(() => {
    if (!presence.ownsExit) return;
    const popup = ref.current;
    if (!popup) return;
    return afterOverlayMotion(popup, presence.onExited);
  }, [presence]);
  return <div ref={ref} popover="auto" role="dialog" aria-labelledby={titleId} inert={!visible}
    onKeyDown={event => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      event.stopPropagation();
      onClose();
    }}
    className={cn(
      'fixed m-0 overflow-y-auto rounded-panel border border-border bg-surface p-3 text-foreground shadow-overlay',
      'motion-menu',
      className,
    )}>
    <div className="flex items-center justify-between gap-2 border-b border-border pb-2">
      <div className="flex min-w-0 items-center gap-2.5">
        {icon}
        <div className="min-w-0">
          <h2 id={titleId} className="text-sm font-medium">{title}</h2>
          {description && <p className="truncate text-xs text-muted">{description}</p>}
        </div>
      </div>
      <Button variant="ghost" className="px-0 text-muted" aria-label="بستن" onClick={onClose} icon={<XIcon size={16}/>}/>
    </div>
    <div className={cn("py-3", bodyClassName)}>{children}</div>
    {footer && <div className="border-t border-border pt-2">{footer}</div>}
  </div>;
}
