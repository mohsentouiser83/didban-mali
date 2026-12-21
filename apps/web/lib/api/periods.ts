import { apiRequest } from './client';

export type FiscalPeriod = {
  fiscal_year: number;
  start_date: string;
  end_date: string;
  is_closed: boolean;
  version: number;
};

// One of the twelve Jalali months of a fiscal year (D30); `month` counts from the year's first month.
export type FiscalMonth = {
  fiscal_year: number;
  month: number;
  start_date: string;
  end_date: string;
  is_closed: boolean;
  version: number;
};

export type FiscalPeriods = {
  current_fiscal_year: number;
  periods: FiscalPeriod[];
};

export type PeriodEvent = {
  action: 'created' | 'closed' | 'reopened';
  version: number;
  reason: string | null;
  actor_name: string | null;
  created_at: string;
};

const resource = (companyId: string) => `/api/companies/${companyId}/periods`;

export const periodsApi = {
  list(companyId: string, signal?: AbortSignal) {
    return apiRequest<FiscalPeriods>(resource(companyId), { signal });
  },
  create(companyId: string, fiscalYear: number) {
    return apiRequest<FiscalPeriod>(resource(companyId), {
      method: 'POST',
      body: { fiscal_year: fiscalYear },
    });
  },
  changeLock(companyId: string, period: FiscalPeriod, isClosed: boolean, reason: string) {
    return apiRequest<FiscalPeriod>(`${resource(companyId)}/${period.fiscal_year}/lock`, {
      method: 'PUT',
      body: { version: period.version, is_closed: isClosed, reason },
    });
  },
  history(companyId: string, fiscalYear: number, signal?: AbortSignal) {
    return apiRequest<PeriodEvent[]>(`${resource(companyId)}/${fiscalYear}/history`, { signal });
  },
  months(companyId: string, fiscalYear: number, signal?: AbortSignal) {
    return apiRequest<FiscalMonth[]>(`${resource(companyId)}/${fiscalYear}/months`, { signal });
  },
  changeMonthLock(companyId: string, month: FiscalMonth, isClosed: boolean, reason: string) {
    return apiRequest<FiscalMonth>(
      `${resource(companyId)}/${month.fiscal_year}/months/${month.month}/lock`,
      { method: 'PUT', body: { version: month.version, is_closed: isClosed, reason } },
    );
  },
  monthHistory(companyId: string, fiscalYear: number, month: number, signal?: AbortSignal) {
    return apiRequest<PeriodEvent[]>(
      `${resource(companyId)}/${fiscalYear}/months/${month}/history`,
      { signal },
    );
  },
};

export type JournalRangeInput = {
  fiscal_year: number;
  start_date: string | null;
  end_date: string | null;
  start_sequence: string | null;
  end_sequence: string | null;
  reason: string;
};
export type JournalRangeLock = JournalRangeInput & {
  id: string;
  actor_id: string;
  created_at: string;
  reopened_at: string | null;
  reopened_by: string | null;
  reopen_reason: string | null;
};
export const journalRangeApi = {
  list: (companyId: string, signal?: AbortSignal) => apiRequest<JournalRangeLock[]>(`${resource(companyId)}/journal-ranges`, { signal }),
  create: (companyId: string, body: JournalRangeInput) => apiRequest<JournalRangeLock>(`${resource(companyId)}/journal-ranges`, { method: 'POST', body }),
  reopen: (companyId: string, lockId: string, reason: string) => apiRequest<JournalRangeLock>(`${resource(companyId)}/journal-ranges/${lockId}/reopen`, { method: 'POST', body: { reason } }),
};
