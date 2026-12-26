'use client';

import { ButtonLink } from '@/components/ui/button';
import { DetailActions, DetailFields, detailIcon, type DetailValue } from '@/components/ui/detail';
import { Dialog } from '@/components/ui/dialog';
import { Panel } from '@/components/ui/panel';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { Cardex, StockDocument } from '@/lib/api/stage-two';
import { formatDate } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';

const states = { available: 'در انبار', in_transit: 'در راه', quarantined: 'قرنطینه' };

export function StockEntryDetail({ row, title, item, unit, warehouse, onClose }: {
  row: StockDocument | Cardex;
  title: string;
  item: string;
  unit?: string | null;
  warehouse: string;
  onClose: () => void;
}) {
  const { company: { company_id: id }, can } = useCompany();
  const quantity = (amount: string) => [formatOrderQuantity(amount), unit].filter(Boolean).join(' ');
  const fields: DetailValue[] = [
    ['تاریخ سند', formatDate(row.document_date), 'date'],
    ['کالا', item, 'type'],
    ['انبار', warehouse, 'warehouse'],
    ['وضعیت کالا', states[row.stock_state], 'status'],
    ['مقدار', quantity(row.quantity), 'group'],
    ['ارزش', formatOrderAmount(row.value_irr), 'amount'],
  ];
  if ('quantity_balance' in row) {
    fields.push(['ماندهٔ مقدار', quantity(row.quantity_balance), 'group'],
      ['ماندهٔ ارزش', formatOrderAmount(row.value_balance_irr), 'balance']);
  }
  if (row.lot_id) fields.push(['شناسهٔ سری کالا', row.lot_id, 'reference']);
  if (row.branch_id) fields.push(['شناسهٔ شعبه', row.branch_id, 'branch']);
  fields.push(['مرجع سند', <bdi key="source" dir="ltr" className="font-mono text-xs">{row.source_document_id}</bdi>, 'reference']);
  const query = new URLSearchParams({ item_id: row.item_id, warehouse_id: row.warehouse_id, stock_state: row.stock_state });
  if (row.branch_id) query.set('branch_id', row.branch_id);
  if (row.lot_id) query.set('lot_id', row.lot_id);
  return <Dialog open placement="end" title={title} icon={detailIcon('warehouse')} onClose={onClose}>
    <div className="space-y-3">
      <Panel className="border border-border">
        <DetailFields fields={fields} className="sm:grid-cols-2" />
      </Panel>
      <DetailActions>
        {'document_type' in row && can('warehouses', 'view') &&
          <ButtonLink variant="soft" icon={detailIcon('history')} href={`/companies/${id}/inventory/cardex?${query}`}>گردش کالا</ButtonLink>}
        {row.journal_id && can('journals', 'view') &&
          <ButtonLink variant="soft" icon={detailIcon('link')} href={`/companies/${id}/journals/${row.journal_id}`}>سند حسابداری</ButtonLink>}
      </DetailActions>
    </div>
  </Dialog>;
}
