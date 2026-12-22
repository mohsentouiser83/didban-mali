'use client';

import { SectionTabs } from '@/components/ui/section-tabs';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { workbooksApi } from '@/lib/api/workbooks';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useTradeOrder, useTradeOrderBranches } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import type { OrderKind } from '@/lib/api/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity, tradeOrderKind } from '@/lib/trade-orders';

import { orderIcons } from './order-icons';
import { OrderApprovalPanel } from './order-approval-panel';
import { PurchaseShipmentsPanel } from './purchase-shipments-panel';
import { OrderReservationsPanel } from './order-reservations-panel';
import { OrderDocuments } from './order-documents';
import { useTradeDocumentAccess } from '@/hooks/use-trade-documents';
import { tradeDocumentLabel } from '@/lib/trade-documents';

export function OrderRecordView({ kind, orderId, listPage }: { kind: OrderKind; orderId: string; listPage: number }) {
  const { company: { company_id: id }, can } = useCompany();
  const movementAccess = useTradeDocumentAccess(kind, 'movement');
  const invoiceAccess = useTradeDocumentAccess(kind, 'invoice');
  const resource = useTradeOrder(kind, orderId);
  const order = resource.data;
  const branches = useTradeOrderBranches(Boolean(order?.branch_id));
  const branchName = branches.data?.find((branch) => branch.id === order?.branch_id)?.name;
  const config = tradeOrderKind[kind];
  const Icon = orderIcons[kind];

  return (
    <>
      <PageHeader icon={<Icon size={24} weight="duotone" />} title={`سفارش ${config.title}`} />
      {resource.loading ? <Panel><SkeletonRows rows={6} /></Panel> : resource.error || !order ? (
        <Panel><ErrorState message={errorMessage(resource.error)} action={
          <Button variant="secondary" onClick={resource.reload}>تلاش دوباره</Button>
        } /></Panel>
      ) : (
        <>
          <Panel className="space-y-4" aria-label="مشخصات سفارش">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={order.status === 'approved' ? 'success' : 'neutral'}>{order.status === 'approved' ? 'تأیید‌شده' : 'پیش‌نویس'}</Badge>
              <p className="text-sm text-muted">نسخهٔ {toPersianDigits(String(order.version))}</p>
            </div>
            <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
              <div><dt className="text-muted">{config.party}</dt><dd className="wrap-anywhere">{order.counterparty_name}</dd></div>
              {order.number && <div><dt className="text-muted">شماره سفارش</dt><dd><bdi dir="ltr">{order.number}</bdi></dd></div>}
              <div><dt className="text-muted">تاریخ سفارش</dt><dd>{formatDate(order.order_date)}</dd></div>
              <div>
                <dt className="text-muted">شعبه</dt>
                <dd className="wrap-anywhere">{branchName ?? (order.branch_id ? <bdi dir="ltr">{order.branch_id}</bdi> : 'بدون تخصیص شعبه')}</dd>
              </div>
              {order.sales_channel_name ? <div><dt className="text-muted">کانال فروش</dt><dd>{order.sales_channel_name}</dd></div> : null}
              {order.contract_id ? <div><dt className="text-muted">نسخه قرارداد</dt><dd>{toPersianDigits(String(order.contract_version ?? '—'))}</dd></div> : null}
              <div className="sm:col-span-2 lg:col-span-3">
                <dt className="text-muted">شناسهٔ سفارش</dt>
                <dd className="wrap-anywhere font-mono"><bdi dir="ltr">{order.id}</bdi></dd>
              </div>
            </dl>
            {order.workbook_import_id ? <ButtonLink download prefetch={false}
              href={workbooksApi.source(id, kind === 'purchase' ? 'purchase-orders' : 'sales-orders', order.workbook_import_id)}>
              دریافت فایل منبع
            </ButtonLink> : null}
          </Panel>
          <SectionTabs label="جزئیات سفارش" sections={[
            { value: "lines", label: "اقلام سفارش", content: <><TableToolbarScope><Panel aria-labelledby="order-record-lines" className="flex min-w-0 flex-col gap-4">
              <PanelTitle id="order-record-lines">اقلام سفارش</PanelTitle>
              {can('reports', 'export') ? <TableExchange><TableDownloadLinks
              path={`/api/companies/${id}/exports/trade/${kind}/orders/${orderId}/lines`} /></TableExchange> : null}
              <Table stickyFirstColumn caption={`مقدار و مبلغ اقلام سفارش ${config.title}`}>
              <THead><tr><TH>کالا</TH><TH>مقدار سفارش</TH><TH className="text-end">قیمت واحد</TH><TH className="text-end">مبلغ ردیف</TH></tr></THead>
              <tbody>
                {order.lines.map((line) => (
                  <TR key={line.id} id={`order-line-${line.id}`}>
                    <TD>{line.item_name}</TD>
                    <TD className="whitespace-nowrap">{formatOrderQuantity(line.quantity)} {line.unit}{line.quantity_evidence?<div className="text-xs text-muted">{formatOrderQuantity(line.quantity_evidence.quantity)} {line.quantity_evidence.unit}{line.quantity_evidence.barcode?<span className="block" dir="ltr">{line.quantity_evidence.barcode}</span>:null}</div>:null}</TD>
                    <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.unit_price_irr)}</TD>
                    <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.subtotal_irr)}</TD>
                  </TR>
                ))}
              </tbody>
              </Table>
              <p className="self-end text-sm font-medium tabular-nums">جمع سفارش <bdi>{formatOrderAmount(order.subtotal_irr)}</bdi></p>
              </Panel></TableToolbarScope>
              <OrderApprovalPanel order={order} onApproved={resource.reload} /></> },
            { value: "shipments", label: "محموله‌ها", content: kind === 'purchase' && <PurchaseShipmentsPanel orderId={orderId}/> },
            { value: "reservations", label: "رزرو موجودی", content: kind === 'sale' && can('inventory','view') && <OrderReservationsPanel order={order}/> },
            { value: "movements", label: tradeDocumentLabel(kind, 'movement'), content: movementAccess.canView && <OrderDocuments kind={kind} orderId={orderId} listPage={listPage} documentType="movement"/> },
            { value: "invoices", label: tradeDocumentLabel(kind, 'invoice'), content: invoiceAccess.canView && <OrderDocuments kind={kind} orderId={orderId} listPage={listPage} documentType="invoice"/> }
          ]}/>

        </>
      )}
    </>
  );
}
