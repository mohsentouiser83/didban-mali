'use client';

import { useState } from 'react';

import { useResource } from '@/hooks/use-resource';
import { apiRequest } from '@/lib/api/client';
import { journalDateToIso } from '@/lib/journal-format';
import { normalizeTableText, type ColumnFilter } from '@/components/ui/table-data';

export const logChannels = { application: 'برنامه', telegram: 'تلگرام', bale: 'بله', system: 'سامانه' };
const methods = ['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE'];

type Cursor = { before_time: string; before_id: string };
type Entry = {
  id: string;
  actor_email: string | null;
  company_name: string | null;
  channel: keyof typeof logChannels;
  operation: string;
  method: string | null;
  status_code: number | null;
  created_at: string;
};
type LogPage = { rows: Entry[]; next: Cursor | null };
type TextField = 'actor_email' | 'company_name' | 'operation' | 'status_code';

export const systemLogsPath = '/api/system-logs';

export function useSystemLogs() {
  const [values, setValues] = useState<Partial<Record<TextField, ColumnFilter>>>({});
  const [dates, setDates] = useState<ColumnFilter>({ query: '' });
  const [search, setSearch] = useState('');
  const [channel, setChannel] = useState('');
  const [method, setMethod] = useState('');
  const [pages, setPages] = useState<Cursor[]>([]);

  const filters = new URLSearchParams();
  for (const [field, condition] of Object.entries(values)) {
    const value = condition.query.trim();
    if (value) filters.set(field, field === 'status_code' ? normalizeTableText(value) : value);
  }
  if (search.trim()) filters.set('search', search.trim().slice(0, 300));
  if (method) filters.set('method', method);
  const channelKey = Object.entries(logChannels).find(([, label]) => label === channel)?.[0];
  if (channelKey) filters.set('channel', channelKey);
  const date = journalDateToIso(dates.query);
  const end = dates.operator === 'range' ? journalDateToIso(dates.through ?? '') : date;
  if (date && dates.operator !== 'max') filters.set('start_date', date);
  if (end && dates.operator !== 'min') filters.set('end_date', end);

  const query = new URLSearchParams(filters);
  const cursor = pages.at(-1);
  if (cursor) {
    query.set('before_time', cursor.before_time);
    query.set('before_id', cursor.before_id);
  }
  const key = `${systemLogsPath}?${query}`;
  const result = useResource(key, (signal) => apiRequest<LogPage>(key, { signal }));

  const textFilter = (field: TextField, maxLength: number) => ({
    condition: values[field] ?? { query: '' },
    exact: true,
    onConditionChange: (condition: ColumnFilter) => {
      setValues((previous) => ({ ...previous, [field]: condition }));
      setPages([]);
    },
    validate: ({ query }: ColumnFilter) => query.trim().length > maxLength
      ? `حداکثر ${maxLength.toLocaleString('fa-IR')} نویسه وارد کنید.` : undefined,
  });

  return {
    result,
    filters,
    filtered: filters.size > 0,
    page: pages.length + 1,
    previous: () => setPages((current) => current.slice(0, -1)),
    next: () => {
      const cursor = result.data?.next;
      if (cursor) setPages((current) => [...current, cursor]);
    },
    refresh: () => {
      setPages([]);
      result.reload();
    },
    serverSearch: { value: search, onChange: (value: string) => { setSearch(value); setPages([]); } },
    serverFilters: {
      0: { condition: dates, onConditionChange: (value: ColumnFilter) => { setDates(value); setPages([]); } },
      1: textFilter('actor_email', 254),
      2: textFilter('company_name', 200),
      3: { value: channel, options: Object.values(logChannels), onChange: (value: string) => { setChannel(value); setPages([]); } },
      4: textFilter('operation', 300),
      5: { value: method, options: methods, onChange: (value: string) => { setMethod(value); setPages([]); } },
      6: {
        ...textFilter('status_code', 3),
        validate: ({ query }: ColumnFilter) => query.trim() && !/^[1-5]\d{2}$/.test(normalizeTableText(query))
          ? 'کد پاسخ باید بین ۱۰۰ و ۵۹۹ باشد.' : undefined,
      },
    },
  };
}
