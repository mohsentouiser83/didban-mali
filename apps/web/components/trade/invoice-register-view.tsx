'use client';

import { useState } from 'react';
import Link from 'next/link';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableToolbarScope } from '@/components/ui/table-tools';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { listInvoiceRegister } from '@/lib/api/trade-documents';
import type { OrderKind } from '@/lib/api/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity, tradeOrderPath } from '@/lib/trade-orders';
import { DocumentStatusBadge } from './document-status-badge';
import { orderIcons } from './order-icons';

const pageSize = 50;

export function InvoiceRegisterView({ kind, returns = false, services = false }: { kind: OrderKind; returns?: boolean; services?: boolean }) {
  const { company: { company_id: id }, can } = useCompany();
  const [page, setPage] = useState(0);
  const resource = useResource(`invoice-register:${id}:${kind}:${returns}:${services}:${page}`, signal =>
    listInvoiceRegister(id, kind, returns, pageSize + 1, page * pageSize, signal, services));
  const path = tradeOrderPath(id, kind);
  const label = kind === 'purchase' ? 'خرید' : 'فروش';
  const title = returns ? `برگشت از ${label}` : services ? 'فاکتورهای خرید خدمات' : kind === 'purchase' ? 'فاکتورهای خرید کالا' : 'فاکتورهای فروش';
  const Icon = orderIcons[kind];
  const permissionModule = kind === 'purchase' ? 'purchasing' : 'sales';
  return <>
    <PageHeader icon={<Icon size={24} weight="duotone"/>} title={title}
      actions={<><ButtonLink href={path}>گردش {label}</ButtonLink>{!returns && can(permissionModule, 'create') && (!services || (can('journals','create') && can('chart_of_accounts','view'))) && <ButtonLink href={`${path}/${services ? "services/new" : "invoices/new"}`} variant="primary">{services ? "فاکتور خرید خدمات جدید" : `فاکتور ${label} جدید`}</ButtonLink>}</>}/>
    <TableToolbarScope><Panel className="space-y-4" aria-busy={resource.loading}>
      <Table stickyFirstColumn caption={title} emptyContent={resource.loading ? <SkeletonRows/> : resource.error ? <ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/> : <EmptyState title="سندی در این فهرست ثبت نشده است."/>}>
        <THead><tr><TH>طرف حساب</TH><TH>مرجع</TH>{returns&&kind==='purchase'&&<TH>نوع</TH>}<TH>تاریخ</TH><TH>مبلغ ثبت‌شده</TH><TH>مبلغ ارزی</TH><TH>وضعیت</TH></tr></THead>
        <tbody>{(!resource.loading && !resource.error ? resource.data : undefined)?.slice(0, pageSize).map(row => <TR key={row.id}>
          <TD>{row.counterparty_name}</TD><TD><Link className="inline-flex min-h-11 items-center text-primary hover:underline" href={`${row.is_service ? `${path}/services/${row.order_id}/${row.invoice_id}` : `${path}/${row.order_id}/documents/invoice/${row.invoice_id}`}${returns?`?return_id=${encodeURIComponent(row.id)}`:""}`}>{row.number ? <bdi dir="ltr">{row.number}</bdi> : row.reference ?? row.invoice_id.slice(0, 8)}</Link></TD>
          {returns&&kind==='purchase'&&<TD>{row.is_service?'خدمات':'کالا'}</TD>}<TD>{formatDate(row.document_date)}</TD><TD>{row.amount_irr!==null?formatOrderAmount(row.amount_irr):'—'}</TD><TD>{row.original_amount!=null?<>{formatOrderQuantity(row.original_amount)} <bdi>{row.currency_code}</bdi></>:'—'}</TD><TD><DocumentStatusBadge status={row.status}/></TD>
        </TR>)}</tbody>
      </Table>
      {!resource.error && (page > 0 || (resource.data?.length ?? 0) > pageSize) && <nav aria-label="صفحه‌های فهرست" className="flex justify-between items-center">
        <Button variant="secondary" disabled={page === 0 || resource.loading} onClick={() => setPage(current => current - 1)}>قبلی</Button>
        <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
        <Button variant="secondary" disabled={resource.loading || (resource.data?.length ?? 0) <= pageSize} onClick={() => setPage(current => current + 1)}>بعدی</Button>
      </nav>}
    </Panel></TableToolbarScope>
  </>;
}
