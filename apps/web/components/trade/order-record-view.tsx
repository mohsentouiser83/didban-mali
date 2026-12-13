'use client';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useTradeOrder, useTradeOrderBranches } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import type { OrderKind } from '@/lib/api/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity, tradeOrderKind, tradeOrderPath, withOrderListPage } from '@/lib/trade-orders';

import { orderIcons } from './order-icons';
import { OrderDocuments } from './order-documents';

export function OrderRecordView({ kind, orderId, listPage }: { kind: OrderKind; orderId: string; listPage: number }) {
  const { company: { company_id: id } } = useCompany();
  const resource = useTradeOrder(kind, orderId);
  const order = resource.data;
  const branches = useTradeOrderBranches(Boolean(order?.branch_id));
  const branchName = branches.data?.find((branch) => branch.id === order?.branch_id)?.name;
  const config = tradeOrderKind[kind];
  const Icon = orderIcons[kind];

  return (
    <>
      <PageHeader icon={<Icon size={24} weight="duotone" />} title={`سفارش ${config.title}`}
        actions={<ButtonLink href={withOrderListPage(tradeOrderPath(id, kind), listPage)}>فهرست سفارش‌ها</ButtonLink>} />
      {resource.loading ? <Panel><SkeletonRows rows={6} /></Panel> : resource.error || !order ? (
        <Panel><ErrorState message={errorMessage(resource.error)} action={
          <Button variant="secondary" onClick={resource.reload}>تلاش دوباره</Button>
        } /></Panel>
      ) : (
        <>
          <Panel className="space-y-4" aria-label="مشخصات سفارش">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="neutral">پیش‌نویس</Badge>
              <p className="text-sm text-muted">نسخهٔ {toPersianDigits(String(order.version))}</p>
            </div>
            <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
              <div><dt className="text-muted">{config.party}</dt><dd className="wrap-anywhere">{order.counterparty_name}</dd></div>
              <div><dt className="text-muted">تاریخ سفارش</dt><dd>{formatDate(order.order_date)}</dd></div>
              <div>
                <dt className="text-muted">شعبه</dt>
                <dd className="wrap-anywhere">{branchName ?? (order.branch_id ? <bdi dir="ltr">{order.branch_id}</bdi> : 'بدون تخصیص شعبه')}</dd>
              </div>
              <div className="sm:col-span-2 lg:col-span-3">
                <dt className="text-muted">شناسهٔ پیش‌نویس</dt>
                <dd className="wrap-anywhere font-mono"><bdi dir="ltr">{order.id}</bdi></dd>
              </div>
            </dl>
          </Panel>
          <Panel aria-labelledby="order-record-lines" className="flex min-w-0 flex-col gap-4">
            <PanelTitle id="order-record-lines">اقلام سفارش</PanelTitle>
            <Table caption={`مقدار و مبلغ اقلام سفارش ${config.title}`}>
              <THead><tr><TH>کالا</TH><TH>مقدار سفارش</TH><TH className="text-end">قیمت واحد</TH><TH className="text-end">مبلغ ردیف</TH></tr></THead>
              <tbody>
                {order.lines.map((line) => (
                  <TR key={line.id} id={`order-line-${line.id}`}>
                    <TD>{line.item_name}</TD>
                    <TD className="whitespace-nowrap">{formatOrderQuantity(line.quantity)} {line.unit}</TD>
                    <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.unit_price_irr)}</TD>
                    <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.subtotal_irr)}</TD>
                  </TR>
                ))}
              </tbody>
            </Table>
            <p className="self-end text-sm font-medium tabular-nums">جمع سفارش <bdi>{formatOrderAmount(order.subtotal_irr)}</bdi></p>
          </Panel>
          <OrderDocuments kind={kind} orderId={orderId} listPage={listPage} />
        </>
      )}
    </>
  );
}
