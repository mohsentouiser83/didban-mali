'use client';

import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState } from 'react';

import { Badge, type BadgeTone } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { RowActions } from '@/components/ui/row-actions';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { usePurchaseWorkflow } from '@/hooks/use-purchase-workflow';
import { errorMessage } from '@/lib/api/messages';
import { purchaseListPath, purchaseStatuses, readPurchaseStatus, type PurchaseStatus } from '@/lib/api/purchase-workflow';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity, orderPageSize, tradeOrderPath } from '@/lib/trade-orders';

import { orderIcons } from './order-icons';
import { RequisitionReview } from './requisition-review';

const statusTones: Record<PurchaseStatus, BadgeTone> = {
  requested: 'neutral', draft: 'warning', approved: 'primary', partial_receipt: 'primary',
  full_receipt: 'success', completed: 'success', dismissed: 'danger',
};

export function PurchaseListView({ page, status }: { page: number; status: PurchaseStatus | '' }) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const { rows: resource, items, warehouses, canViewRequests } = usePurchaseWorkflow(page, status);
  const [selected, setSelected] = useState<string | null>(null);
  const path = tradeOrderPath(id, 'purchase');
  const Icon = orderIcons.purchase;
  const rows = resource.data?.slice(0, orderPageSize) ?? [];
  const hasNext = (resource.data?.length ?? 0) > orderPageSize;
  const statuses = Object.entries(purchaseStatuses).filter(([value]) =>
    canViewRequests || (value !== 'requested' && value !== 'dismissed'));
  function changeStatus(value: string) {
    router.push(purchaseListPath(path, 0, readPurchaseStatus(value)));
  }
  function refresh() {
    resource.reload();
  }
  return <>
    <PageHeader icon={<Icon size={24} />} title="خرید" actions={can('purchasing', 'create') ?
      <ButtonLink href={`${path}/new`} variant="primary" icon={<PlusIcon aria-hidden size={18} />}>سفارش خرید جدید</ButtonLink> : null} />
    <TableToolbarScope><Panel aria-label="فهرست خرید" className="flex min-w-0 flex-col gap-4" aria-busy={resource.loading}>
      <TableExchange>{can('purchasing', 'create') ? <WorkbookImportButton kind="purchase-orders" onConfirmed={refresh}
        renderResult={item => item.effects.map(effect => <ButtonLink key={effect.id} href={`${path}/${effect.id}`}>مشاهدهٔ سفارش</ButtonLink>)} /> : null}</TableExchange>
      <TableExchange>{can('reports', 'export') ? <TableDownloadLinks path={`/api/companies/${id}/exports/trade/purchase/orders`} label="همه سفارش‌ها" /> : null}</TableExchange>
      <Table stickyFirstColumn caption="فهرست خرید" serverFilters={{ 1: {
        value: status ? purchaseStatuses[status] : '', options: statuses.map(([, label]) => label),
        onChange: label => changeStatus(statuses.find(([, value]) => value === label)?.[0] ?? ''),
      } }} emptyContent={resource.loading ? <SkeletonRows /> : resource.error ? <ErrorState message={errorMessage(resource.error)} action={<Button variant="secondary" onClick={resource.reload}>تلاش دوباره</Button>} /> : <EmptyState icon={<Icon size={40} />} title={status ? 'خریدی با این وضعیت وجود ندارد' : 'هنوز خریدی ثبت نشده است'} />}>
        <THead><tr><TH>تأمین‌کننده / کالا</TH><TH>وضعیت</TH><TH>تاریخ</TH><TH className="text-end">مقدار درخواست</TH><TH className="text-end">جمع سفارش</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
        <tbody>{!resource.error && rows.map(row => {
          const name = row.counterparty_name ?? items.data?.find(item => item.id === row.item_id)?.name ?? row.item_id ?? '—';
          const warehouse = warehouses.data?.find(entry => entry.id === row.warehouse_id)?.name ?? row.warehouse_id;
          const href = row.order_id ? purchaseListPath(`${path}/${row.order_id}`, page, status) : undefined;
          const openRequisition = () => setSelected(row.requisition_id);
          return <TR key={row.id} detail={href ?? openRequisition}>
            <TD value={name}>
              {href ? <Link className="inline-flex min-h-11 items-center font-medium text-primary hover:underline"
                href={href}>{name}</Link> :
                <TableDataButton onClick={openRequisition}>{name}</TableDataButton>}
              {warehouse && <div className="text-xs text-muted">{warehouse}</div>}
            </TD>
            <TD><Badge tone={statusTones[row.status]}>{purchaseStatuses[row.status]}</Badge></TD>
            <TD className="whitespace-nowrap">{formatDate(row.order_date)}</TD>
            <TD className="text-end whitespace-nowrap">{row.quantity === null ? '—' : formatOrderQuantity(row.quantity)}</TD>
            <TD className="text-end whitespace-nowrap">{row.subtotal_irr === null ? '—' : formatOrderAmount(row.subtotal_irr)}</TD>
            <TD className="text-end w-px whitespace-nowrap"><RowActions label={`عملیات ${name}`} actions={row.order_id && row.requisition_id ? [{id:'requisition',label:'درخواست اولیه',onSelect:openRequisition}] : []}/></TD>
          </TR>;
        })}</tbody>
      </Table>
      {!resource.error && (page > 0 || hasNext) && <nav aria-label="صفحه‌های خرید" className="flex items-center justify-between gap-2">
        <Button variant="secondary" disabled={!page || resource.loading} onClick={() => router.push(purchaseListPath(path, page - 1, status))}>قبلی</Button>
        <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
        <Button variant="secondary" disabled={!hasNext || resource.loading} onClick={() => router.push(purchaseListPath(path, page + 1, status))}>بعدی</Button>
      </nav>}
    </Panel></TableToolbarScope>
    <DialogPresence>{selected && <RequisitionReview key={selected} recordId={selected} onClose={() => setSelected(null)} onUpdated={refresh} />}</DialogPresence>
  </>;
}
