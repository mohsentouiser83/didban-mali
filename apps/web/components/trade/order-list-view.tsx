'use client';

import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useTradeOrderList } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import type { OrderKind } from '@/lib/api/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount, orderPageSize, tradeOrderKind, tradeOrderPath, withOrderListPage } from '@/lib/trade-orders';

import { orderIcons } from './order-icons';

export function OrderListView({ kind, page }: { kind: OrderKind; page: number }) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const resource = useTradeOrderList(kind, page);
  const config = tradeOrderKind[kind];
  const path = tradeOrderPath(id, kind);
  const Icon = orderIcons[kind];
  const rows = resource.data?.slice(0, orderPageSize) ?? [];
  const hasNext = (resource.data?.length ?? 0) > orderPageSize;

  return (
    <>
      <PageHeader
        icon={<Icon size={24} />}
        title={`سفارش‌های ${config.title}`}
        actions={can(config.module, 'create') ? (
          <ButtonLink href={`${path}/new`} variant="primary" icon={<PlusIcon aria-hidden size={18} />}>
            سفارش {config.title} جدید
          </ButtonLink>
        ) : null}
      />
      <TableToolbarScope><Panel aria-label={`فهرست سفارش‌های ${config.title}`} className="flex min-w-0 flex-col gap-4" aria-busy={resource.loading}>
        <TableExchange>{can(config.module, 'create') ? <WorkbookImportButton
          kind={kind === 'purchase' ? 'purchase-orders' : 'sales-orders'}
          onConfirmed={resource.reload}
          renderResult={(item) => item.effects.map((effect) => (
            <ButtonLink key={effect.id} href={`${path}/${effect.id}`}>مشاهدهٔ سفارش</ButtonLink>
          ))}
        /> : null}</TableExchange>
        <TableExchange>{can('reports', 'export') ? <TableDownloadLinks path={`/api/companies/${id}/exports/trade/${kind}/orders`} /> : null}</TableExchange>
        {resource.loading ? <SkeletonRows /> : resource.error ? (
          <ErrorState message={errorMessage(resource.error)} action={
            <Button variant="secondary" onClick={resource.reload}>تلاش دوباره</Button>
          } />
        ) : <Table stickyFirstColumn caption={`تاریخ، طرف حساب، جمع و وضعیت سفارش‌های ${config.title}`} emptyContent={<EmptyState icon={<Icon size={40} />}
            title={page ? 'سفارشی در این صفحه نیست' : `هنوز سفارش ${config.title} ثبت نشده است`} />}>
            <THead><tr><TH>{config.party}</TH><TH>شماره سفارش</TH><TH>تاریخ سفارش</TH><TH className="text-end">جمع سفارش</TH><TH>وضعیت</TH></tr></THead>
            <tbody>
              {rows.length ? rows.map((row) => {
                const date = formatDate(row.order_date);
                const href = withOrderListPage(`${path}/${row.id}`, page);
                return (
                  <TR key={row.id} detail={href}>
                    <TD><Link className="inline-flex min-h-11 items-center font-medium text-primary hover:underline"
                      href={href} aria-label={`سفارش ${config.title} ${row.counterparty_name}، ${date}`}>
                      {row.counterparty_name}
                    </Link></TD>
                    <TD><bdi dir="ltr">{row.number ?? '—'}</bdi></TD>
                    <TD className="whitespace-nowrap">{date}</TD>
                    <TD className="whitespace-nowrap text-end">{formatOrderAmount(row.subtotal_irr)}</TD>
                    <TD><Badge tone={row.status === 'approved' ? 'success' : 'neutral'}>{row.status === 'approved' ? 'تأیید‌شده' : 'پیش‌نویس'}</Badge></TD>
                  </TR>
                );
              }) : null}
            </tbody>
          </Table>}
        {!resource.error && (page > 0 || hasNext) ? (
          <nav aria-label="صفحه‌های سفارش‌ها" className="flex items-center justify-between gap-2">
            <Button disabled={!page || resource.loading} variant="secondary" onClick={() => router.push(withOrderListPage(path, page - 1))}>قبلی</Button>
            <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
            <Button disabled={!hasNext || resource.loading} variant="secondary" onClick={() => router.push(withOrderListPage(path, page + 1))}>بعدی</Button>
          </nav>
        ) : null}
      </Panel></TableToolbarScope>
    </>
  );
}
