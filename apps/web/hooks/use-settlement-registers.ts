import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { settlementsApi, type Direction, type Settlement } from '@/lib/api/settlements';
import { treasuryApi, type TreasuryTransfer } from '@/lib/api/treasury';
import { stageTwoApi, type OpenItem } from '@/lib/api/stage-two';
import { masterApi } from '@/lib/api/master-data';
import { settlementDirections } from '@/lib/treasury-navigation';
import { useResource } from './use-resource';
import type { WorkSource } from '@/lib/api/finance-work';

function useSettlementDirections(scope?: Direction) {
  const { can } = useCompany();
  return settlementDirections(can).filter(direction => !scope || direction === scope);
}

function followUp(row: OpenItem, direction: Direction, asOf: string): WorkSource | undefined {
  const due = row.due_date && row.due_date <= asOf;
  if (row.open_irr === '0' || (direction === 'payment' && !due)) return;
  const kind = direction === 'payment' ? 'payment_due' : due ? 'collection_due' : 'collection_followup';
  return { kind, source_id: row.invoice_id, as_of: asOf };
}

type SettlementDocument = { date: string } & (
  | { type: 'settlement'; record: Settlement }
  | { type: 'transfer'; record: TreasuryTransfer }
);

export function useSettlementRegister(scope?: Direction, transfersOnly = false, enabled = true) {
  const { company: { company_id: id }, can } = useCompany();
  const allowedDirections = useSettlementDirections(scope);
  const directions = transfersOnly ? [] : allowedDirections;
  const showTransfers = !scope && can('treasury_transfers', 'view');
  const key = enabled && (directions.length || showTransfers) ? `settlements:${id}:${directions}:${showTransfers}` : null;
  const list = useResource(key, async signal => {
    const [batches, transfers] = await Promise.all([
      Promise.all(directions.map(direction => settlementsApi.list(id, direction, signal))),
      showTransfers ? treasuryApi.list(id, signal) : [],
    ]);
    const documents: SettlementDocument[] = [
      ...batches.flat().map(record => ({ type: 'settlement' as const, record, date: record.settlement_date })),
      ...transfers.map(record => ({ type: 'transfer' as const, record, date: record.transfer_date })),
    ];
    return documents.sort((a, b) => b.date.localeCompare(a.date) || b.record.id.localeCompare(a.record.id));
  });
  return { directions, showTransfers, list };
}

export function useOpenItemsRegister(scope?: Direction) {
  const { company: { company_id: id } } = useCompany();
  const directions = useSettlementDirections(scope);
  const params = useSearchParams();
  const asOf = useReportDate('as_of');
  const [party, setParty] = useState(params.get('counterparty_id') ?? '');
  const [invoice, setInvoice] = useState(params.get('invoice') ?? '');
  const query = new URLSearchParams({ as_of: asOf });
  if (party) query.set('counterparty_id', party);
  const parties = useResource(directions.length ? `settlement-parties:${id}` : null,
    signal => masterApi.list(id, 'counterparty', signal));
  const partyOptions = (parties.data ?? []).map(row => ({ id: row.id, label: `${row.name} · ${row.code}` }));
  const result = useResource(directions.length ? `open-items:${id}:${directions}:${query}` : null, async signal => {
    const batches = await Promise.all(directions.map(async direction => {
      const items = await stageTwoApi.openItems(id, direction, query, signal);
      return items.map(row => ({ ...row, direction, work: followUp(row, direction, asOf) }));
    }));
    return batches.flat().sort((a, b) => (a.due_date ?? '9999').localeCompare(b.due_date ?? '9999')
      || a.invoice_date.localeCompare(b.invoice_date) || a.invoice_id.localeCompare(b.invoice_id));
  });
  const rows = (result.data ?? []).filter(row => !invoice || row.invoice_id === invoice);
  return { directions, result, asOf, query, rows, party, setParty, partyOptions, invoice, setInvoice };
}
