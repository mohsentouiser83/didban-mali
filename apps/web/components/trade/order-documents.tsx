'use client';

import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import Link from 'next/link';
import { useState } from 'react';

import { Button, ButtonLink } from '@/components/ui/button';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useTradeDocumentAccess, useTradeDocumentList } from '@/hooks/use-trade-documents';
import { errorMessage } from '@/lib/api/messages';
import type { TradeDocumentScope, TradeDocumentType } from '@/lib/api/trade-documents';
import type { OrderKind } from '@/lib/api/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { tradeDocumentLabel, tradeDocumentPageSize, tradeDocumentPath } from '@/lib/trade-documents';
import { withOrderListPage } from '@/lib/trade-orders';

import { DocumentStatusBadge } from './document-status-badge';

export function OrderDocuments({ kind, orderId, listPage, documentType }: { kind: OrderKind; orderId: string; listPage: number; documentType: TradeDocumentType }) {
  return <AuthorizedDocumentList documentType={documentType} kind={kind} orderId={orderId} listPage={listPage} />;
}

function AuthorizedDocumentList({ documentType, kind, orderId, listPage }: {
  documentType: TradeDocumentType;
  kind: OrderKind;
  orderId: string;
  listPage: number;
}) {
  const { company: { company_id: companyId } } = useCompany();
  const { canView, canCreate } = useTradeDocumentAccess(kind, documentType);
  if (!canView) return null;
  return <DocumentList scope={{ companyId, kind, orderId, documentType }} listPage={listPage} canCreate={canCreate} />;
}

function DocumentList({ scope, listPage, canCreate }: { scope: TradeDocumentScope; listPage: number; canCreate: boolean }) {
  const { can } = useCompany();
  const [page, setPage] = useState(0);
  const resource = useTradeDocumentList(scope, page);
  const label = tradeDocumentLabel(scope.kind, scope.documentType);
  const path = tradeDocumentPath(scope);
  const id = `order-documents-${scope.documentType}`;
  const rows = resource.data?.slice(0, tradeDocumentPageSize) ?? [];
  const hasNext = (resource.data?.length ?? 0) > tradeDocumentPageSize;

  return (
    <TableToolbarScope><Panel aria-labelledby={id} aria-busy={resource.loading} className="flex min-w-0 flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PanelTitle id={id}>{label}</PanelTitle>
        {canCreate ? (
          <ButtonLink href={withOrderListPage(`${path}/new`, listPage)} variant="secondary" icon={<PlusIcon aria-hidden size={18} />}>
            پیش‌نویس {label} جدید
          </ButtonLink>
        ) : null}
      </div>
      {can('reports','export') && !resource.loading && !resource.error && <TableExchange><TableDownloadLinks path={`/api/companies/${scope.companyId}/exports/trade/${scope.kind}/orders/${scope.orderId}/documents/${scope.documentType}`}/></TableExchange>}
      {resource.loading ? <SkeletonRows rows={3} /> : resource.error ? (
        <ErrorState message={errorMessage(resource.error)} action={
          <Button variant="secondary" onClick={resource.reload}>تلاش دوباره</Button>
        } />
      ) : <Table caption={`اسناد ${label} این سفارش`} emptyContent={<EmptyState title={page ? 'در این صفحه پیش‌نویسی نیست.' : `هنوز پیش‌نویس ${label} ثبت نشده است.`} />}>
          <THead><tr><TH>تاریخ</TH><TH>انبار</TH><TH>تعداد اقلام</TH><TH>وضعیت</TH></tr></THead>
          <tbody>
            {rows.length ? rows.map((document) => (
              <TR key={document.id} detail={withOrderListPage(`${path}/${document.id}`, listPage)}>
                <TD className="whitespace-nowrap">
                  <Link href={withOrderListPage(`${path}/${document.id}`, listPage)}
                    className="inline-flex min-h-11 items-center gap-2 font-medium text-primary hover:underline"
                    aria-label={`${label}، ${formatDate(document.document_date)}، ${document.warehouse_name}، ${document.id.slice(0, 8)}`}>
                    {formatDate(document.document_date)} <bdi dir="ltr" className="font-mono text-xs">{document.number ?? document.id.slice(0, 8)}</bdi>
                  </Link>
                </TD>
                <TD>{document.warehouse_name}</TD>
                <TD>{toPersianDigits(String(document.lines.length))}</TD>
                <TD value={document.status === 'posted' ? 'ثبت قطعی' : document.status === 'withdrawn' ? 'ابطال‌شده' : 'پیش‌نویس'}><DocumentStatusBadge status={document.status} /></TD>
              </TR>
            )) : null}
          </tbody>
        </Table>}
      {!resource.error && (page > 0 || hasNext) ? (
        <nav className="flex items-center justify-between gap-2" aria-label={`صفحه‌های ${label}`}>
          <Button variant="secondary" disabled={!page || resource.loading} onClick={() => setPage((value) => value - 1)}>قبلی</Button>
          <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
          <Button variant="secondary" disabled={!hasNext || resource.loading} onClick={() => setPage((value) => value + 1)}>بعدی</Button>
        </nav>
      ) : null}
    </Panel></TableToolbarScope>
  );
}
