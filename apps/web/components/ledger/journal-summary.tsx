import { ArrowLeftDownIcon as ArrowDownLeftIcon } from '@solar-icons/react/linear/arrow-left-down';
import { ArrowRightUpIcon as ArrowUpRightIcon } from '@solar-icons/react/linear/arrow-right-up';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import type { ReactNode } from 'react';

import { DetailSummary } from '@/components/ui/detail';
import type { DisplayUnit } from '@/lib/api/company';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';

type Amounts = { debit: string; credit: string; unit: DisplayUnit };

export function JournalSummary({ debit, credit, unit, children, pending = false }: Amounts & {
  children: ReactNode;
  pending?: boolean;
}) {
  const balanced = !pending && debit === credit;
  const status = pending ? 'مبالغ ناقص' : balanced ? 'تراز است' : 'عدم توازن';
  const tone = pending ? 'text-muted' : balanced ? 'text-success' : 'text-danger';
  return (
    <DetailSummary label="خلاصهٔ سند" amountLabel={balanced ? 'مبلغ سند' : 'جمع بدهکار'}
      amount={formatJournalAmount(debit, unit)} unit={unitLabel[unit]} extra={
        <span role="status" className={`flex items-center gap-1.5 text-sm ${tone}`}>
          {balanced && <CheckCircleIcon size={18} />}{status}
        </span>
      }>
      {children}
    </DetailSummary>
  );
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
