import type { Icon } from '@solar-icons/react/lib/types';
import { toPersianDigits } from '@/lib/format';
import { formatJournalAmount, sumRialAmounts } from '@/lib/journal-format';
import { MetricCard, MetricGrid } from './metric-card';
import { MetricNumber } from './metric-number';

export type RowStatistics = {
  groups?: string[];
  ids?: Record<string, string | null>;
  amountIrr?: string | null;
};

export type Metric = {
  label: string;
  icon: Icon;
  group?: string;
} & ({ kind: 'count' | 'sum' } | { kind: 'distinct'; by: string });

export type ListStatistics = {
  metrics: [Metric, Metric, Metric, Metric];
  page?: boolean;
  loading?: boolean;
  error?: unknown;
};

function metricValue(metric: Metric, rows: RowStatistics[]) {
  const group = metric.group;
  const matches = group === undefined ? rows : rows.filter(row => row.groups?.includes(group));
  if (metric.kind === 'count') return toPersianDigits(String(matches.length));
  if (metric.kind === 'distinct') {
    const ids = new Set(matches.map(row => row.ids?.[metric.by]));
    if (ids.has(undefined) || ids.has(null)) return null;
    return toPersianDigits(String(ids.size));
  }
  const total = sumRialAmounts(matches.map(row => row.amountIrr ?? ''));
  return total === null ? null : formatJournalAmount(total, 'IRR');
}

export function ListStatistics({ statistics, rows }: { statistics: ListStatistics; rows: RowStatistics[] }) {
  if (statistics.error) return null;
  return (
    <div className="border-b border-border p-4">
      {statistics.page && <p className="mb-2 text-xs text-muted">آمار این صفحه</p>}
      <MetricGrid loading={statistics.loading}>
        {statistics.metrics.map(metric => {
          const value = statistics.loading ? null : metricValue(metric, rows);
          return <MetricCard key={metric.label} label={metric.label} icon={metric.icon} value={value ?? (statistics.loading ? 'loading' : 'missing')}>
            {statistics.loading ? <span aria-hidden className="h-7 w-24 rounded-control bg-field-hover motion-safe:animate-loading" />
              : value === null ? <span className="text-sm text-warning">نامشخص · دادهٔ ناقص</span>
              : <><bdi className="text-xl wrap-anywhere"><MetricNumber value={value} count={metric.kind !== 'sum'} /></bdi>
                {metric.kind === 'sum' && <span className="text-xs font-normal text-muted">ریال</span>}</>}
          </MetricCard>;
        })}
      </MetricGrid>
    </div>
  );
}
