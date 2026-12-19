'use client';

import { PlusIcon } from '@phosphor-icons/react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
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
        icon={<Icon size={24} weight="duotone" />}
        title={`سفارش‌های ${config.title}`}
        actions={can(config.module, 'create') ? (
          <ButtonLink href={`${path}/new`} variant="primary" icon={<PlusIcon aria-hidden size={18} />}>
            سفارش {config.title} جدید
          </ButtonLink>
        ) : null}
      />
      <Panel aria-label={`فهرست سفارش‌های ${config.title}`} className="flex min-w-0 flex-col gap-4" aria-busy={resource.loading}>
        <div className="flex flex-wrap gap-2">
          {kind === 'sale' ? <><ButtonLink href={`${path}/quotes`}>پیشنهادهای فروش</ButtonLink><ButtonLink href={`${path}/commercial`}>شرایط تجاری</ButtonLink></> : null}
          {kind === 'purchase' && can('inventory','view') ? <ButtonLink href={`${path}/requisitions`}>درخواست‌های خرید</ButtonLink> : null}
          {can(config.module, 'import') ? <WorkbookImportButton
            kind={kind === 'purchase' ? 'purchase-orders' : 'sales-orders'}
            onConfirmed={resource.reload}
            renderResult={(item) => item.effects.map((effect) => (
              <ButtonLink key={effect.id} href={`${path}/${effect.id}`}>مشاهدهٔ سفارش</ButtonLink>
            ))}
          /> : null}
          {can('settlements', 'view') ? <>
            <ButtonLink href={`${path}/open-items`}>{kind === 'purchase' ? 'بدهی‌های باز' : 'مطالبات باز'}</ButtonLink>
            <ButtonLink href={`${path}/settlements`}>{kind === 'purchase' ? 'پرداخت‌ها' : 'دریافت‌ها'}</ButtonLink>
          </> : null}
          {can(config.module, 'export') ? <TableDownloadLinks path={`/api/companies/${id}/exports/trade/${kind}/orders`} /> : null}
        </div>
        {resource.loading ? <SkeletonRows /> : resource.error ? (
          <ErrorState message={errorMessage(resource.error)} action={
            <Button variant="secondary" onClick={resource.reload}>تلاش دوباره</Button>
          } />
        ) : rows.length ? (
          <Table stickyFirstColumn caption={`تاریخ، طرف حساب، جمع و وضعیت سفارش‌های ${config.title}`}>
            <THead><tr><TH>{config.party}</TH><TH>تاریخ سفارش</TH><TH className="text-end">جمع سفارش</TH><TH>وضعیت</TH></tr></THead>
            <tbody>
              {rows.map((row) => {
                const date = formatDate(row.order_date);
                return (
                  <TR key={row.id}>
                    <TD><Link className="inline-flex min-h-11 items-center font-medium text-primary hover:underline"
                      href={withOrderListPage(`${path}/${row.id}`, page)} aria-label={`سفارش ${config.title} ${row.counterparty_name}، ${date}`}>
                      {row.counterparty_name}
                    </Link></TD>
                    <TD className="whitespace-nowrap">{date}</TD>
                    <TD className="whitespace-nowrap text-end">{formatOrderAmount(row.subtotal_irr)}</TD>
                    <TD><Badge tone={row.status === 'approved' ? 'success' : 'neutral'}>{row.status === 'approved' ? 'تأییدشده' : 'پیش‌نویس'}</Badge></TD>
                  </TR>
                );
              })}
            </tbody>
          </Table>
        ) : (
          <EmptyState icon={<Icon size={40} weight="duotone" />}
            title={page ? 'سفارشی در این صفحه نیست' : `هنوز سفارش ${config.title} ثبت نشده است`} />
        )}
        {!resource.error && (page > 0 || hasNext) ? (
          <nav aria-label="صفحه‌های سفارش‌ها" className="flex items-center justify-between gap-2">
            <Button disabled={!page || resource.loading} variant="secondary" onClick={() => router.push(withOrderListPage(path, page - 1))}>قبلی</Button>
            <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
            <Button disabled={!hasNext || resource.loading} variant="secondary" onClick={() => router.push(withOrderListPage(path, page + 1))}>بعدی</Button>
          </nav>
        ) : null}
      </Panel>
    </>
  );
}
