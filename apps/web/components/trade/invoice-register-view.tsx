'use client';

import { CoinsIcon } from '@solar-icons/react/line-duotone/coins';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';
import { VerifiedCheckIcon as SealCheckIcon } from '@solar-icons/react/line-duotone/verified-check';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useInvoiceRegister } from '@/hooks/use-invoice-register';
import type { OrderKind } from '@/lib/api/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { canBuyServices, invoiceTypes } from '@/lib/trade-navigation';
import { formatOrderAmount, formatOrderQuantity, tradeOrderPath } from '@/lib/trade-orders';
import { DocumentStatusBadge, documentStatusLabels } from './document-status-badge';
import { orderIcons } from './order-icons';

export function InvoiceRegisterView({ kind, returns = false, services = false }: {
  kind?: OrderKind; returns?: boolean; services?: boolean;
}) {
  const { company: { company_id: id }, can } = useCompany();
  const resource = useInvoiceRegister(returns, kind ? { kind, services } : undefined);
  const title = returns ? 'فاکتورهای برگشتی' : 'فاکتورها';
  const Icon = orderIcons[kind ?? 'sale'];
  const types = invoiceTypes(can);
  const initial = kind ?? types.find(option => option.value !== 'quote')?.value;
  const canCreate = services ? canBuyServices(can) : Boolean(initial && types.some(option => option.value === initial));
  const href = kind ? `${tradeOrderPath(id, kind)}/${services ? 'services' : 'invoices'}/new` : `/companies/${id}/trade/new?type=${initial}`;
  const rows = resource.loading || resource.error ? [] : resource.data?.rows ?? [];
  return <>
    <PageHeader icon={<Icon size={24} />} title={!kind ? title : returns ? 'برگشت از ' + (kind === 'purchase' ? 'خرید' : 'فروش')
      : services ? 'فاکتورهای خرید خدمات' : kind === 'purchase' ? 'فاکتورهای خرید کالا و دارایی' : 'فاکتورهای فروش'}
      actions={!returns && canCreate && <ButtonLink href={href} variant="primary">فاکتور جدید</ButtonLink>} />
    <Panel className="space-y-4" aria-busy={resource.loading}>
      <Table assistantRows stickyFirstColumn caption={title}
        statistics={{ page: true, loading: resource.loading, error: resource.error, metrics: [
          { label: returns ? 'تعداد برگشتی‌ها' : 'تعداد فاکتورها', kind: 'count', icon: ReceiptIcon },
          { label: 'پیش‌نویس', kind: 'count', icon: PencilSimpleIcon, group: 'draft' },
          { label: 'ثبت قطعی', kind: 'count', icon: SealCheckIcon, group: 'posted' },
          { label: 'مبلغ اسناد قطعی', kind: 'sum', icon: CoinsIcon, group: 'posted' },
        ] }}
        emptyContent={resource.loading ? <SkeletonRows />
        : resource.error ? <ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>} />
        : <EmptyState title="سندی در این فهرست ثبت نشده است." />}>
        <THead><tr>
          <TH>طرف حساب</TH><TH>مرجع</TH>{!kind && <TH type="options">نوع</TH>}
          {(!kind || (returns && kind === 'purchase')) && <TH type="options">موضوع</TH>}
          <TH>تاریخ</TH><TH>مبلغ ثبت‌شده</TH><TH>مبلغ ارزی</TH><TH>وضعیت</TH>
        </tr></THead>
        <tbody>{rows.map(row => {
          const path = tradeOrderPath(id, row.kind);
          const invoice = row.is_service ? `${path}/services/${row.order_id}/${row.invoice_id}`
            : `${path}/${row.order_id}/documents/invoice/${row.invoice_id}`;
          const href = returns ? `${invoice}?return_id=${encodeURIComponent(row.id)}` : invoice;
          return <TR key={row.id} statistics={{ groups: [row.status], amountIrr: row.amount_irr }} detail={href}>
            <TD>{row.counterparty_name}</TD>
            <TD><Link className="inline-flex min-h-11 items-center text-primary hover:underline"
              href={href}>
              {row.number ? <bdi dir="ltr">{row.number}</bdi> : row.reference ?? row.invoice_id.slice(0, 8)}
            </Link></TD>
            {!kind && <TD>{row.kind === 'purchase' ? 'خرید' : 'فروش'}</TD>}
            {(!kind || (returns && kind === 'purchase')) && <TD>{row.is_service ? 'خدمات' : row.has_assets ? 'دارایی ثابت' : 'کالا'}</TD>}
            <TD>{formatDate(row.document_date)}</TD>
            <TD>{row.amount_irr !== null ? formatOrderAmount(row.amount_irr) : '—'}</TD>
            <TD>{row.original_amount != null ? <>{formatOrderQuantity(row.original_amount)} <bdi>{row.currency_code}</bdi></> : '—'}</TD>
            <TD value={documentStatusLabels[row.status]}><DocumentStatusBadge status={row.status} /></TD>
          </TR>;
        })}</tbody>
      </Table>
      {(resource.page > 1 || resource.hasNext) && <nav aria-label="صفحه‌های فهرست" className="flex justify-between items-center">
        <Button variant="secondary" disabled={resource.page === 1 || resource.loading} onClick={resource.previous}>قبلی</Button>
        <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(resource.page))}</span>
        <Button variant="secondary" disabled={!resource.hasNext || resource.loading} onClick={resource.advance}>بعدی</Button>
      </nav>}
    </Panel>
  </>;
}
