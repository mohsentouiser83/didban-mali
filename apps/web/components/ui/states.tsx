import { ListBulletsIcon } from '@phosphor-icons/react/dist/ssr/ListBullets';
import { WarningCircleIcon } from '@phosphor-icons/react/dist/ssr/WarningCircle';
import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';

// design.md LoadingState, EmptyState, and ErrorState: a skeleton matching the
// content, and distinct copy for empty data, no filter matches, and failure.

export function SkeletonRows({ rows = 4, label = 'در حال بارگذاری' }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-2">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} aria-hidden className="h-11 animate-pulse rounded-control bg-canvas motion-reduce:animate-none" />
      ))}
    </div>
  );
}

export function EmptyState({
  icon = <ListBulletsIcon size={40} weight="duotone" />,
  title,
  description,
  action,
  className,
}: {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn('flex min-w-0 animate-content-reveal flex-col items-center gap-3 px-4 py-10 text-center', className)}>
      <span aria-hidden className="text-primary [&_svg]:size-10">
        {icon}
      </span>
      <h3 className="text-xl font-semibold">{title}</h3>
      {description ? <p className="max-w-md text-sm text-muted">{description}</p> : null}
      {action}
    </div>
  );
}

export function ErrorState({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <div role="alert" className="flex flex-col items-center gap-3 px-4 py-10 text-center">
      <WarningCircleIcon aria-hidden size={32} weight="duotone" className="text-danger" />
      <p className="max-w-md text-sm">{message}</p>
      {action}
    </div>
  );
}
