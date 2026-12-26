'use client';

import { BoxMinimalisticIcon as WarehouseIcon } from '@solar-icons/react/line-duotone/box-minimalistic';
import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RequirePermission } from '@/components/workspace/require-permission';
import { useInventoryScope } from '@/hooks/use-inventory-scope';
import { useResource } from '@/hooks/use-resource';
import { warehouseLabel } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { stageTwoApi } from '@/lib/api/stage-two';
import { toPersianDigits } from '@/lib/format';
import { formatOrderQuantity } from '@/lib/trade-orders';

const states = { available: 'در انبار', quarantined: 'قرنطینه', in_transit: 'در راه' };
const size = 100;

export default function Page() {
  return <RequirePermission module="inventory" action="view"><Balances /></RequirePermission>;
}

function Balances() {
  const { id, items, warehouses } = useInventoryScope();
  const [page, setPage] = useState(0);
  const records = useResource('stock-balances:' + id + ':' + page, signal => stageTwoApi.balances(id,
    new URLSearchParams({ offset: String(page * size), limit: String(size + 1) }), signal));
  const error = records.error || items.error || warehouses.error;
  const loading = records.loading || items.loading || warehouses.loading;
  const rows = loading || error ? [] : records.data ?? [];
  const empty = loading ? <SkeletonRows /> : error ? <ErrorState message={errorMessage(error)}
    action={<Button onClick={() => { items.reload(); warehouses.reload(); records.reload(); }}>تلاش مجدد</Button>} />
    : <EmptyState title="موجودی برای نمایش وجود ندارد." />;
  return <>
    <PageHeader title="موجودی انبار" icon={<WarehouseIcon size={24} />} />
    <Panel className="space-y-4">
      <Table assistantRows stickyFirstColumn caption="موجودی انبار" emptyContent={empty} searchScope="page">
        <THead><tr><TH>کالا</TH><TH>انبار</TH><TH>وضعیت</TH><TH>مالکیت</TH><TH>موجودی</TH>
          <TH>رزرو</TH><TH>قابل فروش</TH><TH>گردش</TH></tr></THead>
        <tbody>{rows.slice(0, size).map(row => {
          const item = items.data?.find(entry => entry.id === row.item_id);
          const query = new URLSearchParams({ item_id: row.item_id, warehouse_id: row.warehouse_id, stock_state: row.stock_state });
          if (row.lot_id) query.set('lot_id', row.lot_id);
          if (row.branch_id) query.set('branch_id', row.branch_id);
          const href = '/companies/' + id + '/inventory/cardex?' + query;
          return <TR key={JSON.stringify([row.item_id, row.warehouse_id, row.branch_id, row.lot_id, row.stock_state, row.ownership])} detail={href}>
            <TD>{item?.name ?? row.item_id} {item?.unit}</TD>
            <TD>{warehouseLabel(warehouses.data ?? [], row.warehouse_id)}</TD>
            <TD>{states[row.stock_state]}</TD><TD>{row.ownership === 'owned' ? 'ملکی' : 'امانی'}</TD>
            <TD>{formatOrderQuantity(row.quantity)}</TD><TD>{formatOrderQuantity(row.reserved_quantity)}</TD>
            <TD>{formatOrderQuantity(row.sellable_quantity)}</TD>
            <TD><ButtonLink variant="ghost" href={href}>گردش کالا</ButtonLink></TD>
          </TR>;
        })}</tbody>
      </Table>
      {(page > 0 || rows.length > size) && <nav aria-label="صفحه‌های موجودی" className="flex items-center justify-between">
        <Button variant="secondary" disabled={!page || loading} onClick={() => setPage(page - 1)}>قبلی</Button>
        <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
        <Button variant="secondary" disabled={rows.length <= size} onClick={() => setPage(page + 1)}>بعدی</Button>
      </nav>}
    </Panel>
  </>;
}
