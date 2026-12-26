import type { Icon } from '@phosphor-icons/react';
import type { ReactNode } from 'react';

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

export function MetricCard({ label, icon: Icon, children }: { label: string; icon: Icon; children: ReactNode }) {
  return (
    <div className="group/metric min-w-0 rounded-control bg-canvas px-4 py-3 hover:bg-primary-soft hover:shadow-sm motion-safe:transition-[background-color,box-shadow,translate] motion-safe:hover:-translate-y-0.5 motion-control">
      <dt className="flex items-center gap-2 text-sm text-muted">
        <span className="grid size-8 shrink-0 place-items-center rounded-control bg-surface text-primary motion-safe:transition-transform motion-safe:group-hover/metric:scale-110 motion-safe:group-hover/metric:-rotate-6 motion-control">
          <Icon aria-hidden size={20} />
        </span>
        {label}
      </dt>
      <dd className="mt-1 flex flex-wrap items-baseline gap-1 font-semibold tabular-nums wrap-anywhere">
        {children}
      </dd>
    </div>
  );
}
