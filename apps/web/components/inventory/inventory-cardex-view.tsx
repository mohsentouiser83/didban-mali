'use client';

import { ArchiveDownIcon as BoxArrowDownIcon } from '@solar-icons/react/line-duotone/archive-down';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useInventoryCardex } from '@/hooks/use-inventory-scope';
import { useResource } from '@/hooks/use-resource';
import { warehouseLabel } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { stageTwoApi, type Cardex } from '@/lib/api/stage-two';
import { formatDate } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';
import { StockEntryDetail } from './stock-entry-detail';

const directions: Record<string, string> = { adjustment: 'تعدیل ارزش', in: 'ورود', out: 'خروج' };

export function InventoryCardexView() {
  const { can } = useCompany();
  const [selected, setSelected] = useState<Cardex>();
  const { id, query, items, warehouses, description, valid, scoped } = useInventoryCardex();
  const records = useResource(valid ? `inventory-cardex:${id}:${query}` : null, signal => stageTwoApi.cardex(id, query, signal));
  const loading = warehouses.loading || items.loading || records.loading;
  const error = warehouses.error || items.error || records.error;
  const name = (key: string) => items.data?.find(row => row.id === key)?.name ?? key;
  const empty = loading ? <SkeletonRows/> : error ? <ErrorState message={errorMessage(error)}
    action={<Button onClick={() => { items.reload(); warehouses.reload(); records.reload(); }}>تلاش مجدد</Button>}/>
    : !valid ? <EmptyState title="انبار در دسترس نیست."/> : <EmptyState title="گردشی برای نمایش وجود ندارد."/>;

  return <>
    <PageHeader title="گردش کالا" description={description} icon={<BoxArrowDownIcon size={24}/>}/>
    <Panel>
      <Table caption="گردش کالا" stickyFirstColumn emptyContent={empty}
        actions={valid && !loading && !error && can('reports', 'export') ?
          <TableDownloadLinks path={`/api/companies/${id}/exports/inventory/cardex`} query={query}/> : null}>
        <THead><tr>
          <TH>کالا</TH><TH>تاریخ</TH>{!scoped && <TH>انبار</TH>}<TH>جهت</TH>
          <TH>مقدار</TH><TH>ارزش (ریال)</TH><TH>مانده مقدار</TH><TH>مانده ارزش (ریال)</TH>
          <TH className="w-px"><span className="sr-only">عملیات</span></TH>
        </tr></THead>
        <tbody>{valid && !loading && !error && records.data?.map(row => <TR key={row.entry_id} detail={() => setSelected(row)}>
          <TD>{name(row.item_id)}</TD><TD>{formatDate(row.document_date)}</TD>
          {!scoped && <TD>{warehouseLabel(warehouses.data ?? [], row.warehouse_id)}</TD>}
          <TD>{directions[row.direction] ?? row.direction}</TD>
          <TD>{formatOrderQuantity(row.quantity)}</TD><TD>{formatOrderAmount(row.value_irr)}</TD>
          <TD>{formatOrderQuantity(row.quantity_balance)}</TD><TD>{formatOrderAmount(row.value_balance_irr)}</TD>
          <TD className="w-px whitespace-nowrap text-end">
            <RowActions label={`عملیات ${name(row.item_id)} ${formatDate(row.document_date)}`}
              actions={[
                { id: 'details', label: 'جزئیات گردش', onSelect: () => setSelected(row) },
                ...(row.journal_id && can('journals','view') ? [{ id: 'journal', label: 'سند حسابداری', href: `/companies/${id}/journals/${row.journal_id}` }] : []),
              ]}/>
          </TD>
        </TR>)}</tbody>
      </Table>
    </Panel>
    {selected && <StockEntryDetail row={selected} title={directions[selected.direction] ?? 'گردش کالا'}
      item={name(selected.item_id)} unit={items.data?.find(item => item.id === selected.item_id)?.unit}
      warehouse={warehouseLabel(warehouses.data ?? [], selected.warehouse_id)} onClose={() => setSelected(undefined)} />}
  </>;
}
