import { useState } from 'react';
import { useCompany } from '@/components/workspace/company-access-provider';
import { listInvoiceRegister } from '@/lib/api/trade-documents';
import { invoiceSources, type RegisterMode, type RegisterSource } from '@/lib/trade-navigation';
import { useResource } from './use-resource';

const pageSize = 50;
type Offsets = Record<string, number>;

async function loadPage(id: string, sources: RegisterSource[], mode: RegisterMode, offsets: Offsets, signal: AbortSignal) {
  const batches = await Promise.all(sources.map(async (register) => {
    const { kind, services } = register;
    const source = services ? 'services' : kind;
    const rows = await listInvoiceRegister(id, register, mode, pageSize + 1, offsets[source] ?? 0, signal);
    return rows.map(row => ({ ...row, kind, source }));
  }));
  const ordered = batches.flat().sort((a, b) =>
    b.document_date.localeCompare(a.document_date) || b.id.localeCompare(a.id));
  const rows = ordered.slice(0, pageSize);
  // Advance only the rows shown, so a busy register cannot skip another register's entries.
  const next = { ...offsets };
  for (const row of rows) next[row.source] = (next[row.source] ?? 0) + 1;
  return { rows, next: ordered.length > pageSize ? next : null };
}

export function useInvoiceRegister(mode: RegisterMode, source?: RegisterSource) {
  const { company: { company_id: id }, can } = useCompany();
  const sources = source?.assetsOnly || source?.services
    ? [source]
    : invoiceSources(can, mode).filter(item => !source || item.kind === source.kind);
  const [pages, setPages] = useState<Offsets[]>([{}]);
  const offsets = pages[pages.length - 1];
  const resource = useResource(sources.length ? JSON.stringify(['invoices', id, mode, sources, offsets]) : null,
    signal => loadPage(id, sources, mode, offsets, signal));
  const next = resource.data?.next;
  return {
    ...resource, page: pages.length, hasNext: Boolean(next),
    previous: () => setPages(pages.slice(0, -1)),
    advance: () => { if (next) setPages([...pages, next]); },
  };
}
