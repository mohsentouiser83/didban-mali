'use client';

import { AltArrowUpIcon } from '@solar-icons/react/linear/alt-arrow-up';
import { useId, useState, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { DetailFields, type DetailValue } from '@/components/ui/detail';
import { DocumentEntryLayout } from '@/components/ui/document-entry';
import { MetricValue } from '@/components/ui/metric-card';
import { Panel } from '@/components/ui/panel';
import { cn } from '@/lib/cn';
import { formatOrderAmount } from '@/lib/trade-orders';
import { netBankAmount } from './bank-fee-field';

type SummaryProps = {
  label: string;
  amount: string | null;
  details?: readonly (readonly [string, ReactNode])[];
};

export function bankDetails(amount: string | null, fee: string | null, direction: 'receipt' | 'payment' | 'transfer') {
  if (!amount || !fee) return [];
  const net = netBankAmount(amount, fee, direction);
  if (net === null) return [];
  return [
    ['کارمزد بانکی', formatOrderAmount(fee)],
    [direction === 'receipt' ? 'واریز به حساب' : 'برداشت از حساب', formatOrderAmount(net)],
  ] as const;
}

export function TreasurySummary({ label, amount, details }: SummaryProps) {
  const [expanded, setExpanded] = useState(false);
  const detailsId = useId();
  const value = amount == null ? 'نامشخص' : formatOrderAmount(amount);
  const hasDetails = Boolean(details?.length);
  return <div className="min-w-0" aria-live="polite">
    {hasDetails && <dl id={detailsId} className={cn('mb-3 space-y-2 text-sm md:block', !expanded && 'hidden')}>
      {details?.map(([title, detail]) => <div key={title} className="flex flex-wrap justify-between gap-1">
        <dt className="text-muted">{title}</dt>
        <dd className="font-medium tabular-nums wrap-anywhere">{detail}</dd>
      </div>)}
    </dl>}
    <div className={cn('flex min-w-0 items-center gap-1', hasDetails && 'md:border-t md:border-border md:pt-3')}>
      <div className="min-w-0 flex-1">
        <p className="text-xs text-muted md:text-sm">{label}</p>
        <MetricValue value={value} className="text-sm font-semibold tabular-nums text-primary wrap-anywhere md:text-xl">
          {value}
        </MetricValue>
      </div>
      {hasDetails && <Button variant="ghost" className="px-0 md:hidden" aria-label="جزئیات مبلغ"
        aria-controls={detailsId} aria-expanded={expanded} onClick={() => setExpanded(!expanded)}
        icon={<AltArrowUpIcon size={16} className={cn('motion-safe:transition-transform motion-control', expanded && 'rotate-180')} />} />}
    </div>
  </div>;
}

export function TreasuryRecord({ fields, children, embedded, ...summary }: SummaryProps & {
  fields: readonly DetailValue[];
  children?: ReactNode;
  embedded?: boolean;
}) {
  return <DocumentEntryLayout summaryLabel="خلاصهٔ سند" embedded={embedded} summary={<TreasurySummary {...summary} />}>
    <Panel className="grid min-w-0 gap-3 @container" aria-label="مشخصات سند">
      <DetailFields fields={fields} className="sm:grid-cols-2 @min-[34rem]:grid-cols-3" />
      {children}
    </Panel>
  </DocumentEntryLayout>;
}
