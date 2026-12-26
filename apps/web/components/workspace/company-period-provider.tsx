'use client';

import { CalendarMarkIcon as CalendarDotsIcon } from '@solar-icons/react/line-duotone/calendar-mark';
import { usePathname, useSearchParams } from 'next/navigation';
import { createContext, useContext, useState, type ReactNode } from 'react';

import { Badge } from '@/components/ui/badge';
import { CompactSelect } from '@/components/ui/selection';
import { useResource } from '@/hooks/use-resource';
import { companyApi } from '@/lib/api/company';
import { periodsApi, type FiscalPeriod, type FiscalPeriods } from '@/lib/api/periods';
import { toPersianDigits } from '@/lib/format';

import { useCompany } from './company-access-provider';
import { headerSelectorClasses } from './header-control';

const PeriodContext = createContext<{
  data?: FiscalPeriods;
  period?: FiscalPeriod;
  year?: number;
  options: { value: string; label: string }[];
  loading: boolean;
  error: unknown;
  select: (year: number) => void;
  reload: () => void;
  setData: (data: FiscalPeriods) => void;
} | null>(null);

export function CompanyPeriodProvider({ children, initialPeriods }: { children: ReactNode; initialPeriods?: FiscalPeriods }) {
  const { company, can, loading: accessLoading } = useCompany();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const linkedYear = searchParams.get('fiscal_year');
  const [selection, setSelection] = useState<{ linkedYear: string | null; year?: number }>({
    linkedYear,
    year: linkedYear && /^\d{4}$/.test(linkedYear) ? Number(linkedYear) : undefined,
  });
  // Evidence links can carry the exact budget year. Retain the selected year
  // when leaving that link and allow subsequent header changes.
  if (selection.linkedYear !== linkedYear) {
    setSelection({
      linkedYear,
      year: linkedYear && /^\d{4}$/.test(linkedYear) ? Number(linkedYear) : selection.year,
    });
  }
  function select(year: number) {
    setSelection({ linkedYear, year });
  }
  const numbering = pathname.endsWith('/settings/numbering') && can('document_numbering', 'view');
  const resource = useResource(can('periods', 'view') ? `periods:${company.company_id}` : null, (signal) =>
    periodsApi.list(company.company_id, signal),
    initialPeriods,
  );
  const settings = useResource(numbering && !can('periods', 'view') ? `numbering-year:${company.company_id}` : null,
    signal => companyApi.numberSeries(company.company_id, null, { signal }));
  const currentYear = resource.data?.current_fiscal_year ?? settings.data?.[0]?.fiscal_year;
  const years = resource.data?.periods ?? [];
  const availableYears = new Set(years.map(row => row.fiscal_year));
  if (currentYear) {
    availableYears.add(currentYear);
    // Numbering can be configured for the following year before it is opened.
    if (numbering) availableYears.add(currentYear + 1);
  }
  const year = selection.year && availableYears.has(selection.year) ? selection.year : currentYear;
  const period = years.find(candidate => candidate.fiscal_year === year);
  const options = [...availableYears].sort((a, b) => b - a).map(value => {
    const row = years.find(candidate => candidate.fiscal_year === value);
    const status = row ? row.is_closed ? 'بسته' : 'باز' : resource.data ? 'تعریف نشده' : null;
    const label = `سال مالی ${toPersianDigits(String(value))}`;
    return { value: String(value), label: status ? `${label} · ${status}` : label };
  });
  return <PeriodContext.Provider value={{ ...resource, loading: accessLoading || resource.loading || settings.loading, period, year, options, select }}>{children}</PeriodContext.Provider>;
}

export function useCompanyPeriod() {
  const value = useContext(PeriodContext);
  if (!value) throw new Error('useCompanyPeriod must be used inside CompanyPeriodProvider');
  return value;
}

export function WorkspacePeriod() {
  const { can } = useCompany();
  const { year, options, data, error, loading, select } = useCompanyPeriod();
  if (!can('periods', 'view') && !options.length) return null;
  return (
    <div className="min-w-36 flex-1 md:w-auto md:max-w-56 md:flex-none" aria-live="polite">
      {options.length ? (
        <CompactSelect
          id="workspace-fiscal-period"
          label="سال مالی"
          className={headerSelectorClasses}
          triggerIcon={<CalendarDotsIcon size={18} />}
          value={String(year ?? '')}
          required
          options={options}
          onChange={event => select(Number(event.target.value))}
        />
      ) : data ? (
        <Badge>دورهٔ مالی جاری تعریف نشده است</Badge>
      ) : error ? (
        <Badge>دورهٔ مالی در دسترس نیست</Badge>
      ) : loading ? <Badge>دریافت دوره‌های مالی…</Badge> : null}
    </div>
  );
}
