'use client';

import { CoinsIcon } from '@solar-icons/react/line-duotone/coins';
import { ListUnorderedIcon as ListBulletsIcon } from '@solar-icons/react/linear/list-unordered';
import { BoxIcon as PackageIcon } from '@solar-icons/react/line-duotone/box';
import { BoxMinimalisticIcon as WarehouseIcon } from '@solar-icons/react/line-duotone/box-minimalistic';
import { ArchiveDownIcon as ArchiveBoxIcon } from '@solar-icons/react/bold-duotone/archive-down';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Badge } from '@/components/ui/badge';
import { OpeningInventoryImport } from './opening-inventory-import';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useInventoryDocuments } from '@/hooks/use-inventory-documents';
import { errorMessage } from '@/lib/api/messages';
import type { StockDocument } from '@/lib/api/stage-two';
import { formatDate } from '@/lib/format';
import { inventoryDocumentLabels, issueTypes, receiptTypes, type InventoryDirection, type InventoryDocumentType } from '@/lib/inventory-documents';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';
import { InventoryPagination } from './inventory-pagination';
import { InventoryDocumentWorkflow } from './inventory-document-workflow';
import { StockEntryDetail } from './stock-entry-detail';

export function InventoryDocumentsView({direction}: {direction: InventoryDirection}) {
  const {company: {company_id: id}, can} = useCompany();
  const params = useSearchParams();
  const types = direction === 'in' ? receiptTypes : issueTypes;
  const initialType = params.get('type') ?? '';
  const [type, setType] = useState(initialType in types ? initialType : '');
  const [page, setPage] = useState(0);
  const [workflow, setWorkflow] = useState(false);
  const [selected, setSelected] = useState<StockDocument>();
  const [busy, setBusy] = useState(false);
  const [workflowType, setWorkflowType] = useState('');
  const {records, items, warehouses, itemLabel, warehouseLabel} = useInventoryDocuments(direction, type, page);
  const title = direction === 'in' ? 'رسید انبار' : 'خروج انبار';
  const options = Object.entries(types).map(([value, label]) => ({value, label}));
  const startWorkflow = () => {setWorkflowType(type === 'other' ? '' : type); setWorkflow(true);};
  const closeWorkflow = () => {if (!busy) {setWorkflow(false); records.reload();}};
  const loading = records.loading || items.loading || warehouses.loading;
  const error = records.error || items.error || warehouses.error;
  const empty = loading ? <SkeletonRows/> : error ? <ErrorState message={errorMessage(error)} action={<Button onClick={() => {records.reload();items.reload();warehouses.reload();}}>تلاش مجدد</Button>}/> : <EmptyState title={type ? "سندی مطابق فیلتر یافت نشد." : "سندی برای نمایش وجود ندارد."}/>;

  return <>
    <PageHeader icon={<ArchiveBoxIcon size={24}/>} title={title}
      actions={<Button onClick={startWorkflow}>ثبت و بازبینی {title}</Button>}/>
    <Panel className="space-y-4">
      <Table stickyFirstColumn
        statistics={{ page: true, loading, error, metrics: [
          { label: 'تعداد ردیف‌ها', kind: 'count', icon: ListBulletsIcon },
          { label: 'کالاهای متمایز', kind: 'distinct', icon: PackageIcon, by: 'item' },
          { label: 'انبارهای متمایز', kind: 'distinct', icon: WarehouseIcon, by: 'warehouse' },
          { label: 'جمع ارزش', kind: 'sum', icon: CoinsIcon },
        ] }}
        actions={direction === 'in' ? <OpeningInventoryImport onConfirmed={records.reload}/> : null}
        caption={`ردیف‌های قطعی ${title}`} emptyContent={empty} serverFilters={{ 0: {
        value: options.find(option => option.value === type)?.label ?? '',
        options: options.map(option => option.label),
        onChange: label => { setType(options.find(option => option.label === label)?.value ?? ''); setPage(0); },
      } }}>
        <THead><tr><TH>نوع سند</TH><TH>تاریخ</TH><TH>کالا</TH><TH>انبار</TH><TH>مقدار</TH><TH>ارزش (ریال)</TH><TH>مرجع سند</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
        <tbody>{!loading && !error && records.data?.slice(0,25).map(row => <TR key={row.id} detail={() => setSelected(row)}
          statistics={{ ids: { item: row.item_id, warehouse: row.warehouse_id }, amountIrr: row.value_irr }}>
          <TD value={row.document_type === 'other' ? types.other : inventoryDocumentLabels[row.document_type]}><Badge tone="primary">{row.document_type === 'other' ? types.other : inventoryDocumentLabels[row.document_type]}</Badge></TD>
          <TD>{formatDate(row.document_date)}</TD><TD>{itemLabel(row.item_id)}</TD><TD>{warehouseLabel(row.warehouse_id)}</TD>
          <TD>{formatOrderQuantity(row.quantity)}</TD><TD>{formatOrderAmount(row.value_irr)}</TD>
          <TD><span dir="ltr" aria-label={row.source_document_id}>{row.source_document_id.slice(0,8)}</span></TD>
          <TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${itemLabel(row.item_id)} ${formatDate(row.document_date)}`} actions={[
            { id: 'details', label: 'جزئیات ردیف', onSelect: () => setSelected(row) },
            ...(row.journal_id && can('journals','view') ? [{ id: 'journal', label: "سند حسابداری", href: `/companies/${id}/journals/${row.journal_id}` }] : []),
          ]}/></TD>
        </TR>)}</tbody>
      </Table>
      <InventoryPagination page={page} count={records.data?.length ?? 0} onPage={setPage}/>
    </Panel>
    {selected && <StockEntryDetail row={selected} title={selected.document_type === 'other' ? types.other : inventoryDocumentLabels[selected.document_type]}
      item={itemLabel(selected.item_id)} unit={items.data?.find(item => item.id === selected.item_id)?.unit}
      warehouse={warehouseLabel(selected.warehouse_id)} onClose={() => setSelected(undefined)} />}
    <Dialog open={workflow} title={`ثبت و بازبینی ${title}`} size="lg" onClose={closeWorkflow}>
      <div className="space-y-4">
        <SelectField id="inventory-workflow-type" label="نوع سند" value={workflowType} placeholder="انتخاب نوع سند" disabled={busy}
          options={options.filter(option => option.value !== 'other')} onChange={event => setWorkflowType(event.target.value)}/>
        {workflowType ? <InventoryDocumentWorkflow key={workflowType} type={workflowType as InventoryDocumentType}
          onChanged={records.reload} busy={busy} onBusy={setBusy}/> : null}
      </div>
    </Dialog>
  </>;
}
