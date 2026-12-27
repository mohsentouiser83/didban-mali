'use client';

import { useState } from 'react';
import { useResource } from '@/hooks/use-resource';
import { financeWorkApi, type FinanceAction } from '@/lib/api/finance-work';
import { journalsApi } from '@/lib/api/journals';
import { stageTwoApi } from '@/lib/api/stage-two';
import { workAmount, workKindLabels } from '@/lib/finance-work-format';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

export type AutomationKind = Exclude<FinanceAction['action'], 'report_delivery'>;
const pageSize = 100;

export function useAutomationSources(companyId: string, kind: AutomationKind | undefined, sourceId: string) {
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState('');
  const offset = page * pageSize;
  const journalAction = kind === 'journal_draft' || kind === 'journal_approval_routing';
  const caseAction = kind === 'case_reminder' || kind === 'case_assignment';
  const direction = kind === 'collection_reminder' ? 'receipt' : 'payment';
  const today = journalDateToIso(journalDateInput())!;
  const journals = useResource(journalAction ? `automation-journals:${companyId}:${kind}:${page}:${search}` : null,
    signal => journalsApi.list(companyId, { status: kind === 'journal_draft' ? 'posted' : 'draft', search, offset, limit: pageSize }, signal));
  const cases = useResource(caseAction ? `automation-cases:${companyId}:${page}` : null,
    signal => financeWorkApi.list(companyId, { offset, limit: pageSize }, signal));
  const invoices = useResource(kind && !journalAction && !caseAction ? `automation-invoices:${companyId}:${direction}:${today}` : null,
    signal => stageTwoApi.openItems(companyId, direction, new URLSearchParams({ as_of: today }), signal));
  const active = journalAction ? journals : caseAction ? cases : invoices;
  const options = [
    ...(journals.data ?? []).filter(row => kind === 'journal_draft' ? !row.reverses_id : row.kind === 'manual')
      .map(row => ({ value: row.id, label: `${row.number ?? row.provisional_number} · ${row.description || formatDate(row.document_date)}` })),
    ...(cases.data ?? []).filter(row => row.current.status !== 'resolved')
      .map(row => ({ value: row.id, label: `${workKindLabels[row.evidence.source.kind]} · ${row.current.note}` })),
    ...(invoices.data ?? []).filter(row => row.open_irr !== '0')
      .map(row => ({ value: row.invoice_id, label: `${row.counterparty_name} · ${row.invoice_reference} · ${workAmount(row.open_irr)}` })),
  ];
  return {
    journalAction, search, page, setPage, options,
    changeSearch: (value: string) => { setSearch(value); setPage(0); },
    more: (journalAction || caseAction) && active.data?.length === pageSize,
    loading: active.loading, error: active.error, reload: active.reload,
    sourceLabel: options.find(row => row.value === sourceId)?.label,
    journal: journals.data?.find(row => row.id === sourceId),
    workCase: cases.data?.find(row => row.id === sourceId),
    invoice: invoices.data?.find(row => row.invoice_id === sourceId),
  };
}
