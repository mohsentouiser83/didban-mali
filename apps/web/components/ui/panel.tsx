import type { HTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export function Panel({ className, ...props }: HTMLAttributes<HTMLElement>) {
  return <section className={cn('rounded-panel border border-border bg-surface p-5 md:p-7', className)} {...props} />;
}

export function PanelTitle({ icon, children, id }: { icon?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <h2 id={id} className="flex items-center gap-2 text-sm font-medium text-foreground">
      {icon}
      {children}
    </h2>
  );
}
