import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { settlementsApi, type Direction } from '@/lib/api/settlements';
import { stageTwoApi, type OpenItem } from '@/lib/api/stage-two';
import { masterApi } from '@/lib/api/master-data';
import { sumRialAmounts } from '@/lib/journal-format';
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

export function useSettlementRegister(scope?: Direction) {
  const { company: { company_id: id } } = useCompany();
  const directions = useSettlementDirections(scope);
  const list = useResource(directions.length ? `settlements:${id}:${directions}` : null, async signal => {
    const batches = await Promise.all(directions.map(direction => settlementsApi.list(id, direction, signal)));
    return batches.flat().sort((a, b) => b.settlement_date.localeCompare(a.settlement_date) || b.id.localeCompare(a.id));
  });
  return { directions, list };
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
  const totals = directions.map(direction => ({
    direction,
    amount: sumRialAmounts(rows.filter(row => row.direction === direction).map(row => row.open_irr)),
  }));
  return { directions, result, asOf, query, rows, totals, party, setParty, partyOptions, invoice, setInvoice };
}
