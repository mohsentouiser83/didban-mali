'use client';

import { useId, useState } from 'react';
import { AltArrowUpIcon } from '@solar-icons/react/linear/alt-arrow-up';
import { Button } from '@/components/ui/button';
import { MetricValue } from '@/components/ui/metric-card';
import { cn } from '@/lib/cn';
import { toPersianDigits } from '@/lib/format';
import { formatOrderQuantity, parseOrderDecimal, scaledTradeDecimal } from '@/lib/trade-orders';

type MovementLine = { unit?: string; quantity: string };

function quantitiesByUnit(lines: MovementLine[]) {
  const amounts = new Map<string, bigint>();
  for (const line of lines) {
    const quantity = parseOrderDecimal(line.quantity);
    if (!line.unit || !quantity || quantity === '0') return [];
    amounts.set(line.unit, (amounts.get(line.unit) ?? 0n) + scaledTradeDecimal(quantity));
  }
  return Array.from(amounts, ([unit, amount]) => {
    const digits = amount.toString().padStart(7, '0');
    return { unit, quantity: formatOrderQuantity(digits.slice(0, -6) + '.' + digits.slice(-6)) };
  });
}

export function MovementSummary({ lines }: { lines: MovementLine[] }) {
  const [expanded, setExpanded] = useState(false);
  const detailsId = useId();
  const amounts = quantitiesByUnit(lines);
  const count = toPersianDigits(String(lines.length));
  const single = amounts.length === 1 ? amounts[0] : undefined;
  const value = single ? `${single.quantity} ${single.unit}` : amounts.length ? `${count} ردیف` : 'نامشخص';
  return <div className="min-w-0" aria-live="polite">
    {amounts.length > 1 && <dl id={detailsId} className={cn('mb-3 space-y-2 text-sm md:block', !expanded && 'hidden')}>
      {amounts.map(({ unit, quantity }) => <div key={unit} className="flex flex-wrap justify-between gap-1">
        <dt className="text-muted">{unit}</dt><dd className="font-medium tabular-nums">{quantity}</dd>
      </div>)}
    </dl>}
    <div className="flex min-w-0 items-center gap-1">
      <div className="min-w-0 flex-1">
        <p className="text-xs text-muted md:text-sm">{amounts.length > 1 ? 'جمع به تفکیک واحد' : `جمع مقدار · ${count} ردیف`}</p>
        <MetricValue value={value} className="text-sm font-semibold text-primary tabular-nums wrap-anywhere md:text-xl">
          {value}
        </MetricValue>
      </div>
      {amounts.length > 1 && <Button variant="ghost" className="px-0 md:hidden" aria-label="جمع مقدار به تفکیک واحد"
        aria-controls={detailsId} aria-expanded={expanded} onClick={() => setExpanded(!expanded)}
        icon={<AltArrowUpIcon size={16} className={cn('motion-safe:transition-transform motion-control', expanded && 'rotate-180')} />} />}
    </div>
  </div>;
}
