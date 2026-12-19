import type { HTMLAttributes, ReactNode, TdHTMLAttributes, ThHTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

// design.md Shared Tables: horizontal scrolling stays inside the table and
// headers stay visible; each table states its purpose in its caption.

export function Table({ caption, children, className, stickyFirstColumn = false }: {
  caption: string; children: ReactNode; className?: string; stickyFirstColumn?: boolean;
}) {
  return (
    <div className={cn('relative min-w-0 overflow-x-auto rounded-panel bg-surface', className)}>
      <table className={cn(
        'w-full border-collapse text-sm tabular-nums',
        stickyFirstColumn && [
          '[&_thead_th:first-child]:sticky [&_thead_th:first-child]:start-0 [&_thead_th:first-child]:z-[2] [&_thead_th:first-child]:bg-canvas',
          '[&_tbody_tr>:first-child]:sticky [&_tbody_tr>:first-child]:start-0 [&_tbody_tr>:first-child]:z-[1] [&_tbody_tr>:first-child]:bg-surface',
          '[&_tbody_tr:hover>:first-child]:bg-canvas [&_tbody_tr:focus-within>:first-child]:bg-canvas',
        ],
      )}>
        <caption className="sr-only">{caption}</caption>
        {children}
      </table>
    </div>
  );
}

export function THead({ children }: { children: ReactNode }) {
  return <thead className="sticky top-0 z-[1] bg-canvas text-xs text-muted">{children}</thead>;
}

export function TH({ className, ...props }: ThHTMLAttributes<HTMLTableCellElement>) {
  return <th scope="col" className={cn('whitespace-nowrap px-3 py-2.5 text-start font-medium', className)} {...props} />;
}

export function TR({ className, ...props }: HTMLAttributes<HTMLTableRowElement>) {
  return <tr className={cn('border-t border-border/70 hover:bg-canvas focus-within:bg-canvas transition-colors duration-(--duration-control)', className)} {...props} />;
}

export function TD({ className, ...props }: TdHTMLAttributes<HTMLTableCellElement>) {
  return <td className={cn('px-3 py-2.5 align-middle', className)} {...props} />;
}
