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
import { canBuyAssets, canBuyServices, invoiceSources, invoiceTypes, type RegisterMode } from '@/lib/trade-navigation';
import { formatOrderAmount, formatOrderQuantity, tradeOrderPath } from '@/lib/trade-orders';
import { DocumentStatusBadge, documentStatusLabels } from './document-status-badge';
import { orderIcons } from './order-icons';

export function InvoiceRegisterView({ kind, mode = 'invoices', services = false, assetsOnly = false }: {
  kind?: OrderKind; mode?: RegisterMode; services?: boolean; assetsOnly?: boolean;
}) {
  const { company: { company_id: id, profile }, can } = useCompany();
  const returns = mode === 'returns';
  const choosing = mode === 'returnSources';
  const resource = useInvoiceRegister(mode, kind ? { kind, services, assetsOnly,
    excludeAssets: kind === 'purchase' && !assetsOnly && !services && mode === 'invoices' } : undefined);
  const title = choosing ? 'انتخاب فاکتور مبنا برای برگشت'
    : returns ? !kind ? 'فاکتورهای برگشتی' : kind === 'purchase' ? 'برگشت از خرید' : 'برگشت از فروش'
    : assetsOnly ? 'فاکتور خرید دارایی' : services ? 'فاکتور خرید خدمات'
    : kind === 'purchase' ? 'فاکتور خرید' : 'فاکتور فروش';
  const Icon = orderIcons[kind ?? 'sale'];
  const types = invoiceTypes(can);
  const canCreate = returns ? invoiceSources(can, 'returnSources').some(source => !kind || source.kind === kind)
    : assetsOnly ? can('purchasing', 'create') && canBuyAssets(can, profile)
    : services ? canBuyServices(can) : types.some(option => option.value === kind);
  const href = returns ? `/companies/${id}/trade/returns/new${kind ? '?kind=' + kind : ''}` : assetsOnly ? `/companies/${id}/fixed-assets/purchases/new`
    : kind ? `${tradeOrderPath(id, kind)}/${services ? 'services' : 'invoices'}/new` : '';
  const showSubject = !kind || (kind === 'purchase' && !services && !assetsOnly);
  const rows = resource.loading || resource.error ? [] : resource.data?.rows ?? [];
  return <>
    <PageHeader icon={<Icon size={24} />} title={title}
      actions={!choosing && canCreate && <ButtonLink href={href} variant="primary">{returns ? 'فاکتور برگشتی جدید' : `ثبت ${title}`}</ButtonLink>} />
    <Panel className="space-y-4" aria-busy={resource.loading}>
      <Table stickyFirstColumn caption={title}
        statistics={choosing ? undefined : { loading: resource.loading, error: resource.error, metrics: [
          { label: returns ? 'تعداد برگشتی‌ها' : 'تعداد فاکتورها', kind: 'count', icon: ReceiptIcon },
          { label: 'پیش‌نویس', kind: 'count', icon: PencilSimpleIcon, group: 'draft' },
          { label: 'ثبت قطعی', kind: 'count', icon: SealCheckIcon, group: 'posted' },
          { label: 'مبلغ اسناد قطعی', kind: 'sum', icon: CoinsIcon, group: 'posted' },
        ] }}
        emptyContent={resource.loading ? <SkeletonRows />
        : resource.error ? <ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>} />
        : <EmptyState title={choosing ? "فاکتور قطعی قابل برگشت در دسترس نیست." : "سندی در این فهرست ثبت نشده است."} />}>
        <THead><tr>
          <TH>طرف حساب</TH><TH>مرجع</TH>{!kind && <TH type="options">نوع</TH>}
          {showSubject && <TH type="options">موضوع</TH>}
          <TH>تاریخ</TH><TH>مبلغ ثبت‌شده</TH><TH>مبلغ ارزی</TH><TH>وضعیت</TH>
        </tr></THead>
        <tbody>{rows.map(row => {
          const path = tradeOrderPath(id, row.kind);
          const invoice = row.is_service ? `${path}/services/${row.order_id}/${row.invoice_id}`
            : `${path}/${row.order_id}/documents/invoice/${row.invoice_id}`;
          const href = returns ? `${invoice}?return_id=${encodeURIComponent(row.id)}` : choosing ? `${invoice}?new_return=1` : invoice;
          return <TR key={row.id} statistics={{ groups: [row.status], amountIrr: row.amount_irr }} detail={href}>
            <TD>{row.counterparty_name}</TD>
            <TD><Link className="inline-flex min-h-11 items-center text-primary hover:underline"
              href={href}>
              {row.number ? <bdi dir="ltr">{row.number}</bdi> : row.reference ?? row.invoice_id.slice(0, 8)}
            </Link></TD>
            {!kind && <TD>{row.kind === 'purchase' ? 'خرید' : 'فروش'}</TD>}
            {showSubject && <TD>{row.is_service ? 'خدمات' : row.has_assets ? 'کالا و دارایی' : 'کالا'}</TD>}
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
