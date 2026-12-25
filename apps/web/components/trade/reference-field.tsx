'use client';

import { useState, type ComponentProps } from 'react';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi, type ReferenceKind, type ReferenceOption } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';

const size = 50;
function option(row: ReferenceOption) {
  return { value: row.id, label: [row.name, row.code, row.unit].filter(Boolean).join(' · ') };
}

type Props = Omit<ComponentProps<typeof SelectField>, 'options' | 'value'> & {
  kind: ReferenceKind;
  value: string;
  records?: ReferenceOption[];
};

export function ReferenceField({ kind, records, value, ...props }: Props) {
  const { company: { company_id: id } } = useCompany();
  const [query, setQuery] = useState<{ term: string; page: number }>();
  const [selected, setSelected] = useState<ReferenceOption>();
  const initial = records && !query?.term && !query?.page;
  const results = useResource(query && !initial ? JSON.stringify([id, kind, query]) : null, async signal => {
    if (!query) return [];
    if (query.term) await new Promise<void>(resolve => setTimeout(resolve, 200));
    signal.throwIfAborted();
    return masterApi.options(id, kind, signal, query.term, query.page * size);
  });
  const rows = initial ? records : results.data;
  const current = records?.find(row => row.id === value)
    ?? rows?.find(row => row.id === value)
    ?? (selected?.id === value ? selected : undefined);
  const lookup = useResource(value && !current ? JSON.stringify([id, kind, value]) : null,
    signal => masterApi.options(id, kind, signal, '', 0, value));
  const choice = current ?? lookup.data?.[0];
  const error = results.error || lookup.error;
  return <SelectField {...props} value={value} options={choice ? [option(choice)] : []}
    error={props.error ?? (lookup.error ? errorMessage(lookup.error) : undefined)}
    remote={{
      results: (rows ?? []).slice(0, size).map(option),
      loading: results.loading,
      error: error ? errorMessage(error) : undefined,
      more: (rows?.length ?? 0) > size,
      onSearch: (term, page) => setQuery({ term: term.trim(), page }),
    }}
    onChange={event => {
      setSelected(rows?.find(row => row.id === event.target.value));
      props.onChange?.(event);
    }} />;
}
