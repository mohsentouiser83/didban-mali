'use client';

import { createContext, useContext, useState, type ReactNode } from 'react';

import { Badge } from '@/components/ui/badge';
import { useResource } from '@/hooks/use-resource';
import { periodsApi, type FiscalPeriod, type FiscalPeriods } from '@/lib/api/periods';
import { toPersianDigits } from '@/lib/format';

import { useCompany } from './company-access-provider';

const PeriodContext = createContext<{
  data?: FiscalPeriods;
  period?: FiscalPeriod;
  loading: boolean;
  error: unknown;
  select: (year: number) => void;
  reload: () => void;
  setData: (data: FiscalPeriods) => void;
} | null>(null);

export function CompanyPeriodProvider({ children }: { children: ReactNode }) {
  const { company, can } = useCompany();
  const [selectedYear, select] = useState<number>();
  const resource = useResource(can('periods', 'view') ? `periods:${company.company_id}` : null, (signal) =>
    periodsApi.list(company.company_id, signal),
  );
  const year = selectedYear ?? resource.data?.current_fiscal_year;
  const period = resource.data?.periods.find((candidate) => candidate.fiscal_year === year);
  return <PeriodContext.Provider value={{ ...resource, period, select }}>{children}</PeriodContext.Provider>;
}

export function useCompanyPeriod() {
  const value = useContext(PeriodContext);
  if (!value) throw new Error('useCompanyPeriod must be used inside CompanyPeriodProvider');
  return value;
}

export function WorkspacePeriod() {
  const { can } = useCompany();
  const { period, data, error } = useCompanyPeriod();
  if (!can('periods', 'view')) return null;
  return (
    <div className="order-last w-full md:order-none md:w-auto" aria-live="polite">
      {period ? (
        <Badge tone={period.is_closed ? 'neutral' : 'success'}>
          سال مالی {toPersianDigits(String(period.fiscal_year))} · {period.is_closed ? 'بسته' : 'باز'}
        </Badge>
      ) : data ? (
        <Badge>دورهٔ مالی جاری تعریف نشده است</Badge>
      ) : error ? (
        <Badge>دورهٔ مالی در دسترس نیست</Badge>
      ) : null}
    </div>
  );
}
