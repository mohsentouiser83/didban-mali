'use client';

import type { Icon } from '@solar-icons/react/lib/types';
import type { ReactNode } from 'react';
import { cn } from '@/lib/cn';
import { useReveal } from './reveal';

export function MetricGrid({ children, loading }: { children: ReactNode; loading?: boolean }) {
  return (
    <div className="@container">
      <dl aria-label="آمار فهرست" aria-live="polite" aria-busy={loading}
        className="grid gap-3 @min-[29rem]:grid-cols-2 @min-[59rem]:grid-cols-4">
        {children}
      </dl>
    </div>
  );
}

export function MetricValue({ value, children, className }: { value: string; children: ReactNode; className?: string }) {
  const ref = useReveal<HTMLSpanElement>(value, 'metric');
  return <span ref={ref} className={cn('block motion-safe:animate-metric-reveal', className)}>{children}</span>;
}

export function MetricCard({ label, icon: Icon, children, value }: { label: string; icon: Icon; children: ReactNode; value?: string }) {
  return (
    <div className="group/metric min-w-0 rounded-control border border-border bg-surface px-4 py-3 hover:bg-field motion-surface">
      <dt className="flex items-center gap-2 text-sm text-muted">
        <span className="grid size-8 shrink-0 place-items-center rounded-control bg-primary-soft text-primary motion-safe:transition-transform motion-safe:group-hover/metric:scale-105 motion-control">
          <Icon aria-hidden size={20} />
        </span>
        {label}
      </dt>
      <dd className="mt-1 font-semibold tabular-nums wrap-anywhere">
        <MetricValue value={value ?? (typeof children === 'string' ? children : '')} className="flex flex-wrap items-baseline gap-1">{children}</MetricValue>
      </dd>
    </div>
  );
}
