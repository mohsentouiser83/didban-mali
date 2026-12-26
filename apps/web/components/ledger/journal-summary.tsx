import { ArrowLeftDownIcon as ArrowDownLeftIcon } from '@solar-icons/react/linear/arrow-left-down';
import { ArrowRightUpIcon as ArrowUpRightIcon } from '@solar-icons/react/linear/arrow-right-up';
import { AltArrowUpIcon } from '@solar-icons/react/linear/alt-arrow-up';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { useId, useState } from 'react';

import { Button } from '@/components/ui/button';
import { MetricValue } from '@/components/ui/metric-card';
import type { DisplayUnit } from '@/lib/api/company';
import { cn } from '@/lib/cn';
import { toPersianDigits } from '@/lib/format';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';

type Amounts = { debit: string; credit: string; unit: DisplayUnit };

export function JournalSummary({ debit, credit, unit, difference = '0', incomplete = 0 }: Amounts & {
  difference?: string;
  incomplete?: number;
}) {
  const [expanded, setExpanded] = useState(false);
  const id = useId();
  const balanced = difference === '0';
  const missingSide = difference.startsWith('-') ? 'بدهکار' : 'بستانکار';
  const amount = (value: string) => `${formatJournalAmount(value, unit)} ${unitLabel[unit]}`;
  const total = amount(balanced ? debit : difference.replace(/^-/, ''));
  return <div className="min-w-0" aria-live="polite">
    <dl id={id} className={cn('mb-3 space-y-3 text-sm md:block', !expanded && 'hidden')}>
      {([['جمع بدهکار', debit], ['جمع بستانکار', credit]] as const).map(([label, value]) =>
        <div key={label} className="flex flex-wrap justify-between gap-1">
          <dt className="text-muted">{label}</dt>
          <dd className="font-medium tabular-nums wrap-anywhere"><bdi>{amount(value)}</bdi></dd>
        </div>)}
    </dl>
    <div className="flex min-w-0 items-center gap-1 md:border-t md:border-border md:pt-3">
      <div className="min-w-0 flex-1">
        <p className="text-xs text-muted md:text-sm">{balanced ? 'مبلغ سند' : `اختلاف · کسری ${missingSide}`}</p>
        <MetricValue value={total} className={cn('text-sm font-semibold tabular-nums wrap-anywhere md:text-xl',
          balanced ? 'text-primary' : 'text-danger')}>
          <bdi>{total}</bdi>
        </MetricValue>
        {incomplete > 0 ? <p className="mt-1 text-xs text-muted">{toPersianDigits(String(incomplete))} ردیف ناقص</p>
          : balanced && <p className="mt-1 flex items-center gap-1 text-xs text-success"><CheckCircleIcon size={16} />تراز است</p>}
      </div>
      <Button className="px-0 md:hidden" variant="ghost" aria-label="جمع بدهکار و بستانکار" aria-controls={id}
        aria-expanded={expanded} onClick={() => setExpanded(!expanded)}
        icon={<AltArrowUpIcon size={16} aria-hidden className={cn('motion-safe:transition-transform', expanded && 'rotate-180')} />} />
    </div>
  </div>;
}

export function JournalBalance({ debit, credit, unit, difference }: Amounts & { difference?: string }) {
  return (
    <div className="grid gap-3 rounded-panel bg-analytical-soft p-4 text-sm sm:grid-cols-2">
      {([['جمع بدهکار', debit, ArrowDownLeftIcon], ['جمع بستانکار', credit, ArrowUpRightIcon]] as const).map(([label, value, Icon]) =>
        <div key={label} className="flex flex-wrap items-center justify-between gap-2 sm:nth-2:border-s sm:nth-2:border-accent/30 sm:nth-2:ps-4">
          <span className={Icon === ArrowDownLeftIcon ? 'flex items-center gap-2 text-analytical' : 'flex items-center gap-2 text-primary'}><Icon size={18} />{label}</span>
          <bdi className="font-medium tabular-nums wrap-anywhere">{formatJournalAmount(value, unit)} {unitLabel[unit]}</bdi>
        </div>)}
      {difference && difference !== '0' && <div className="flex flex-wrap justify-between gap-2 border-t border-accent/30 pt-3 text-danger sm:col-span-2">
        <span>اختلاف</span>
        <bdi className="font-medium tabular-nums wrap-anywhere">{formatJournalAmount(difference, unit)} {unitLabel[unit]}</bdi>
      </div>}
    </div>
  );
}
