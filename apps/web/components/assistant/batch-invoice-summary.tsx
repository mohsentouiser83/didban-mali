'use client';

import { useResource } from '@/hooks/use-resource';
import { useCompany } from '@/components/workspace/company-access-provider';
import { tradeOrdersApi } from '@/lib/api/trade-orders';
import { masterApi } from '@/lib/api/master-data';
import { type InvoiceIntent } from '@/lib/api/assistant';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';
import { errorMessage } from '@/lib/api/messages';

export function BatchInvoiceSummary({ invoice }: { invoice: InvoiceIntent }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const order = useResource(invoice.order_id ? `batch-order:${id}:${invoice.order_id}` : null,
    (signal) => tradeOrdersApi.get(id, invoice.kind, invoice.order_id!, signal));
  const warehouses = useResource(invoice.warehouse_id && can('warehouses','view') ? `batch-warehouses:${id}` : null,
    (signal) => masterApi.list(id, 'warehouse', signal));
  const warehouse = warehouses.data?.find((row) => row.id === invoice.warehouse_id);
  return <div className="space-y-1 text-xs">
    {order.loading && <p role="status" className="text-muted">در حال دریافت اطلاعات سفارش</p>}
    {!!order.error && <p role="alert" className="text-danger">{errorMessage(order.error)}</p>}
    {order.data && <p>طرف حساب: {order.data.counterparty_name}</p>}
    {warehouse && <p>انبار: {warehouse.name}</p>}
    {invoice.lines?.map((row, index) => {
      const line = order.data?.lines.find((item) => item.id === row.order_line_id);
      return <div key={index} className="flex flex-wrap justify-between gap-1">
        <span>{line ? `${line.item_name} · ردیف ${line.position.toLocaleString('fa-IR')}` : 'ردیف سفارش'} · {formatOrderQuantity(row.quantity)} {line?.unit}</span>
        {row.unit_price_irr && <span>{formatOrderAmount(row.unit_price_irr)} / واحد</span>}
      </div>;
    })}
  </div>;
}
