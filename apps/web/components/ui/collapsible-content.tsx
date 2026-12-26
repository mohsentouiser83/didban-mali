import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';

export function CollapsibleContent({ id, expanded, className, children }: {
  id: string;
  expanded: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div id={id} inert={!expanded} aria-hidden={!expanded} className={cn(
      'grid min-w-0 motion-safe:transition-[grid-template-rows,opacity] motion-safe:duration-(--duration-content)',
      expanded ? 'grid-rows-[1fr] opacity-100 motion-safe:ease-(--ease-reveal)'
        : 'grid-rows-[0fr] opacity-0 motion-safe:ease-(--ease-exit)',
      className,
    )}>
      <div className="min-h-0 min-w-0 overflow-clip">{children}</div>
    </div>
  );
}
