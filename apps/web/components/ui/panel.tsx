import type { HTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export function Panel({ className, ...props }: HTMLAttributes<HTMLElement>) {
  return <section className={cn('rounded-panel bg-surface p-4 motion-surface md:p-5', className)} {...props} />;
}

export function PanelTitle({ icon, children, id, actions }: { icon?: ReactNode; children: ReactNode; id?: string; actions?: ReactNode }) {
  const title = (
    <h2 id={id} className="flex items-center gap-2 text-base font-medium text-foreground">
      {icon}
      {children}
    </h2>
  );
  return actions ? <div className="flex flex-wrap items-center justify-between gap-2">{title}{actions}</div> : title;
}
