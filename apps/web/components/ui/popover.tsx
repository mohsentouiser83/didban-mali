'use client';

import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from 'react';
import { XIcon } from '@phosphor-icons/react/dist/csr/X';
import { Button } from './button';
import { cn } from '@/lib/cn';

export function Popover({ anchor, title, children, footer, onClose, width = 320, icon, description, className, bodyClassName }: {
  anchor: HTMLElement;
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
  useEffect(() => { closeRef.current = onClose; }, [onClose]);
  useLayoutEffect(() => {
    const popup = ref.current;
    if (!popup) return;
    function position() {
      if (!popup || !anchor.isConnected) return;
      const rect = anchor.getBoundingClientRect();
      const edge = 8, gap = 5;
      const panelWidth = Math.min(width, window.innerWidth - edge * 2);
      const below = window.innerHeight - rect.bottom - edge - gap;
      const above = rect.top - edge - gap;
      const upward = below < 300 && above > below;
      const preferredLeft = getComputedStyle(anchor).direction === 'rtl' ? rect.right - panelWidth : rect.left;
      Object.assign(popup.style, {
        right: 'auto', left: `${Math.min(Math.max(edge, preferredLeft), window.innerWidth - panelWidth - edge)}px`,
        width: `${panelWidth}px`, top: upward ? 'auto' : `${rect.bottom + gap}px`,
        bottom: upward ? `${window.innerHeight - rect.top + gap}px` : 'auto',
        maxHeight: `${Math.max(120, upward ? above : below)}px`,
      });
    }
    function toggle(event: Event) {
      if ((event as ToggleEvent).newState === 'closed') closeRef.current();
    }
    position();
    popup.addEventListener('toggle', toggle);
    popup.showPopover();
    (popup.querySelector<HTMLElement>('input:not([type="hidden"]):not([aria-hidden="true"]), [role="combobox"]') ?? popup.querySelector<HTMLElement>('button:not([disabled])'))?.focus();
    window.addEventListener('resize', position);
    window.addEventListener('scroll', position, true);
    return () => {
      popup.removeEventListener('toggle', toggle);
      window.removeEventListener('resize', position);
      window.removeEventListener('scroll', position, true);
      if (popup.matches(':popover-open')) popup.hidePopover();
      if (anchor.isConnected && (!document.activeElement || popup.contains(document.activeElement) || document.activeElement === document.body)) anchor.focus();
    };
  }, [anchor, width]);
  return <div ref={ref} popover="auto" role="dialog" aria-labelledby={titleId}
    className={cn("fixed m-0 overflow-y-auto rounded-panel border border-border bg-surface p-3 text-foreground shadow-overlay", className)}>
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
