'use client';

import type { Icon } from '@solar-icons/react/lib/types';
import type { ReactNode } from 'react';
import { cn } from '@/lib/cn';
import { Button } from './button';
import { NavigationLink } from './navigation-motion';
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

export function DashboardMetric({ label, icon: Icon, value, children, note, href, onClick }: {
  label: string;
  icon: Icon;
  value: string;
  children: ReactNode;
  note?: ReactNode;
  href?: string;
  onClick?: () => void;
}) {
  const className = 'grid min-w-0 grid-cols-1 content-start items-start justify-items-stretch gap-1 rounded-summary border border-border/70 bg-surface px-4 py-3 text-start font-normal text-foreground motion-surface';
  const content = <>
    <span className="flex items-center justify-between gap-2 text-sm text-muted">
      {label}
      <Icon aria-hidden size={17} className="shrink-0 opacity-75" />
    </span>
    <MetricValue value={value} className="text-base font-semibold leading-snug tabular-nums wrap-anywhere sm:text-lg">
      {children}
    </MetricValue>
    {note && <span className="text-xs leading-relaxed text-muted">{note}</span>}
  </>;
  if (href) return <NavigationLink href={href} className={cn(className, 'hover:border-primary/40 hover:bg-field')}>{content}</NavigationLink>;
  if (onClick) return <Button variant="ghost" aria-haspopup="dialog" className={cn(className, 'hover:border-primary/40 hover:bg-field')} onClick={onClick}>{content}</Button>;
  return <div className={className}>{content}</div>;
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
