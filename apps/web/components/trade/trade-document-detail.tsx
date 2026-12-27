'use client';

import { AltArrowLeftIcon as CaretLeftIcon } from '@solar-icons/react/linear/alt-arrow-left';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { useSearchParams } from 'next/navigation';
import { useState, type ComponentProps } from 'react';

import { MovementSummary } from '@/components/inventory/movement-summary';
import { Button } from '@/components/ui/button';
import { DetailActions, DetailFields, detailIcon, type DetailValue } from '@/components/ui/detail';
import { Dialog } from '@/components/ui/dialog';
import { DocumentEntryLayout } from '@/components/ui/document-entry';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { Popover } from '@/components/ui/popover';
import { SectionTabs } from '@/components/ui/section-tabs';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { TradeDocument, TradeDocumentLine, TradeDocumentScope } from '@/lib/api/trade-documents';
import type { Order } from '@/lib/api/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount } from '@/lib/journal-format';
import { availableMatchQuantity, oppositeDocumentType, tradeDocumentLabel, tradeDocumentPath } from '@/lib/trade-documents';
import { formatOrderAmount, formatOrderQuantity, orderDraftSubtotal, tradeOrderPath, withOrderListPage } from '@/lib/trade-orders';

import { PurchaseAssetUnits } from './purchase-asset-units';
import { DocumentStatusBadge } from './document-status-badge';
import { InvoiceTotals } from './invoice-entry';

type DocumentProps = {
  document: TradeDocument;
  order?: Order;
  label: string;
  scope: TradeDocumentScope;
  listPage: number;
  canViewOpposite?: boolean;
  sections: ComponentProps<typeof SectionTabs>['sections'];
};

function invoiceSubtotal(lines: TradeDocumentLine[]) {
  return lines.length ? orderDraftSubtotal(lines.map(line => ({
    quantity: line.quantity,
    unit_price_irr: line.unit_price_irr ?? '',
  }))) : null;
}

export function TradeDocumentDetail({ document, order, scope, label, listPage, canViewOpposite, sections }: DocumentProps) {
  const invoice = scope.documentType === 'invoice';
  const name = invoice ? 'فاکتور' : label;
  const params = useSearchParams();
  const requestedReturn = params.has('return_id') || params.get('new_return') === '1';
  const [referenceAnchor, setReferenceAnchor] = useState<HTMLElement | null>(null);
  const partyLabel = scope.kind === 'purchase' ? 'تأمین‌کننده' : 'مشتری';
  const reference = document.number ?? document.id.slice(0, 8);
  const fields: DetailValue[] = [
    ['تاریخ ' + name, formatDate(document.document_date), 'date'],
    [partyLabel, order?.counterparty_name ?? '—', 'person'],
    ['وضعیت', <DocumentStatusBadge key="status" status={document.status} />, 'status'],
    [document.number ? 'شماره ' + name : 'شناسهٔ ' + name,
      <Button key="reference" variant="ghost" className="px-0" aria-haspopup="dialog" aria-expanded={Boolean(referenceAnchor)}
        aria-label={`نمایش شناسهٔ کامل ${name} ${reference}`} onClick={event => setReferenceAnchor(event.currentTarget)}>
        <bdi dir="ltr" className="font-mono">{reference}</bdi>
        <CaretLeftIcon size={16} aria-hidden />
      </Button>, 'reference'],
    ['نسخه', toPersianDigits(String(document.version)), 'version'],
  ];
  if (document.warehouse_id) fields.push(['انبار', document.warehouse_name, 'warehouse']);
  const amounts: DetailValue[] = [];
  if (document.currency_code) {
    amounts.push(['مبلغ ارزی', <bdi key="currency">{document.original_currency_amount ? formatOrderQuantity(document.original_currency_amount) : '—'} {document.currency_code}</bdi>, 'amount']);
    amounts.push(['نرخ ارز', document.rate_irr ? formatOrderAmount(document.rate_irr) : '—', 'amount']);
    if (document.rate_source) amounts.push(['منبع نرخ', document.rate_source, 'source']);
  }
  const summary = invoice ? <InvoiceTotals subtotal={invoiceSubtotal(document.lines)} currency="ریال">
    {amounts.length > 0 && <DetailFields fields={amounts} className="grid-cols-1 sm:grid-cols-1" />}
  </InvoiceTotals> : <MovementSummary lines={document.lines} />;
  return (
    <div className="grid min-w-0 gap-3 max-sm:pb-16">
      <DocumentEntryLayout summary={summary} summaryLabel={`خلاصهٔ ${name}`}>
        <Panel aria-label={`مشخصات ${name}`} className="@container">
          <DetailFields fields={fields} className="sm:grid-cols-2 @min-[34rem]:grid-cols-3" />
          <Popover anchor={referenceAnchor} onClose={() => setReferenceAnchor(null)}
            title={`شناسهٔ ${name}`} icon={detailIcon('fingerprint')}>
            <bdi dir="ltr" className="font-mono text-sm wrap-anywhere">{document.id}</bdi>
          </Popover>
        </Panel>
        <Panel className="grid min-w-0 gap-3 @container">
          <PanelTitle>اقلام {name} ({toPersianDigits(String(document.lines.length))})</PanelTitle>
          <DocumentLines key={`${document.id}:${document.version}`} document={document} order={order} scope={scope}
            listPage={listPage} canViewOpposite={canViewOpposite} label={label} />
        </Panel>
      </DocumentEntryLayout>
      <SectionTabs label={`عملیات ${label}`} initialValue={requestedReturn ? 'returns' : undefined} sections={sections} />
    </div>
  );
}

function DocumentLines({ document, order, scope, listPage, canViewOpposite, label }: Omit<DocumentProps, 'sections'>) {
  const { can } = useCompany();
  const invoice = scope.documentType === 'invoice';
  const opposite = oppositeDocumentType(scope.documentType);
  const [selected, select] = useState<TradeDocumentLine>();
  const { companyId, kind, orderId } = scope;
  const canViewAssets = can('asset_register', 'view') && can('asset_categories', 'view') && can('journals', 'view');
  const orderPath = withOrderListPage(`${tradeOrderPath(companyId, kind)}/${orderId}`, listPage);
  const oppositePath = tradeDocumentPath({ ...scope, documentType: opposite });
  const exportPath = `/api/companies/${companyId}/exports/trade/${kind}/orders/${orderId}/documents/${scope.documentType}/${document.id}`;
  const orderLines = new Map(order?.lines.map(line => [line.id, line]));
  const amount = (line: TradeDocumentLine, withUnit = false) => {
    const value = invoiceSubtotal([line]);
    return value ? (withUnit ? formatOrderAmount(value) : formatJournalAmount(value, 'IRR')) : '—';
  };
  const quantity = (line: TradeDocumentLine) => `${formatOrderQuantity(line.quantity)} ${line.unit}`;
  const ordered = (line: TradeDocumentLine) => {
    const original = orderLines.get(line.order_line_id);
    return original ? `${formatOrderQuantity(original.quantity)} ${original.unit}` : '—';
  };
  const quantityLabel = invoice ? 'مقدار' : document.status === 'posted' ? 'مقدار ثبت‌شده' : 'مقدار پیش‌نویس';
  const assetAction = (line: TradeDocumentLine) => line.asset_category_id && (
    document.status === 'posted' && canViewAssets
      ? <PurchaseAssetUnits line={line} source={{ companyId, orderId, invoiceId: document.id, lineId: line.id }} />
      : <span>دارایی ثابت</span>
  );
  const matches = (line: TradeDocumentLine) => line.matches.map(match =>
    <Link key={match.document_line_id} className="flex min-h-11 flex-wrap items-center gap-x-1.5 text-primary hover:underline"
      href={`${withOrderListPage(`${oppositePath}/${match.document_id}`, listPage)}#document-line-${match.document_line_id}`}>
      {tradeDocumentLabel(kind, opposite)} <bdi dir="ltr" className="font-mono text-xs">{match.document_id.slice(0, 8)}</bdi>
      <span className="text-muted">· {formatOrderQuantity(match.quantity)} {line.unit}</span>
    </Link>
  );
  const fields: DetailValue[] = [];
  if (selected) {
    fields.push(['قلم', selected.item_name, 'type'], [quantityLabel, quantity(selected), 'group']);
    if (invoice) {
      fields.push(['قیمت واحد', selected.unit_price_irr ? formatOrderAmount(selected.unit_price_irr) : '—', 'amount'],
        ['مبلغ ردیف', amount(selected, true), 'amount']);
    }
    if (document.warehouse_id && !selected.asset_category_id) {
      fields.push(['مقدار سفارش', ordered(selected), 'group']);
      if (invoice) fields.push(['قیمت واحد سفارش', formatOrderAmount(selected.order_unit_price_irr), 'amount']);
    }
    if (!invoice && selected.lot_id) fields.push(['شناسهٔ سری کالا', selected.lot_id, 'reference']);
    if (!invoice && canViewOpposite) {
      const remaining = availableMatchQuantity(selected);
      fields.push(['قابل‌تطبیق با فاکتور', remaining ? `${formatOrderQuantity(remaining)} ${selected.unit}` : '۰', 'group']);
    }
    if (selected.unit_discount) fields.push(['تخفیف هر واحد', document.currency_code
      ? `${formatOrderQuantity(selected.unit_discount)} ${document.currency_code}` : formatOrderAmount(selected.unit_discount), 'amount']);
  }

  return <>
    <Table caption={`اقلام ${label}`} stickyFirstColumn searchScope="all" actions={can('reports', 'export') && <>
      <TableDownloadLinks path={`${exportPath}/lines`} label="اقلام" />
      {canViewOpposite && <TableDownloadLinks path={`${exportPath}/matches`} label="تطبیق‌ها" />}
    </>}>
      <THead><tr>
        <TH>قلم</TH>
        {!invoice && <TH className="hidden @min-[32rem]:table-cell">مقدار سفارش</TH>}
        <TH className="hidden @min-[32rem]:table-cell">{quantityLabel}</TH>
        {invoice && <TH type="amount" className="hidden text-end @min-[42rem]:table-cell">قیمت واحد (ریال)</TH>}
        {invoice && <TH type="amount" className="hidden text-end @min-[32rem]:table-cell">جمع ردیف (ریال)</TH>}
        {canViewOpposite && <TH className="hidden @min-[58rem]:table-cell">تطبیق پیشنهادی</TH>}
      </tr></THead>
      <tbody>{document.lines.map(line => (
        <TR key={line.id} id={`document-line-${line.id}`} detail={() => select(line)}>
          <TD className="sm:min-w-48">
            <Button variant="ghost" className="w-full justify-between px-0 text-start" onClick={() => select(line)}>
              <span className="wrap-anywhere">{line.item_name}
                {!invoice && orderLines.has(line.order_line_id) && <span className="text-xs text-muted">
                  {' '}· ردیف {toPersianDigits(String(orderLines.get(line.order_line_id)!.position))}
                </span>}
              </span>
              <CaretLeftIcon size={16} className="shrink-0" />
            </Button>
            <div className="flex flex-wrap items-center justify-between gap-2 @min-[32rem]:hidden">
              <span className="text-muted">{invoice ? quantity(line) : `سفارش ${ordered(line)}`}</span>
              <bdi className="font-medium text-primary">{invoice ? amount(line, true) : quantity(line)}</bdi>
            </div>
            {invoice && <div className="mt-1 text-xs text-muted @min-[42rem]:hidden">
              قیمت واحد {line.unit_price_irr ? formatOrderAmount(line.unit_price_irr) : '—'}
            </div>}
            {canViewOpposite && !line.asset_category_id && <div className="text-xs @min-[58rem]:hidden">
              {line.matches.length ? matches(line) : <span className="block pt-2 text-muted">بدون تطبیق</span>}
            </div>}
            {line.asset_category_id && <div className="mt-2">{assetAction(line)}</div>}
          </TD>
          {!invoice && <TD className="hidden whitespace-nowrap @min-[32rem]:table-cell">{ordered(line)}</TD>}
          <TD className="hidden whitespace-nowrap @min-[32rem]:table-cell">{quantity(line)}</TD>
          {invoice && <TD className="hidden text-end @min-[42rem]:table-cell">{line.unit_price_irr ? formatJournalAmount(line.unit_price_irr, 'IRR') : '—'}</TD>}
          {invoice && <TD className="hidden text-end font-medium text-primary @min-[32rem]:table-cell">{amount(line)}</TD>}
          {canViewOpposite && <TD className="hidden @min-[58rem]:table-cell">{line.asset_category_id ? '—' : line.matches.length ? matches(line) : <span className="text-muted">بدون تطبیق</span>}</TD>}
        </TR>
      ))}</tbody>
    </Table>
    <Dialog open={Boolean(selected)} onClose={() => select(undefined)} icon={detailIcon('receipt')}
      title={`ردیف ${toPersianDigits(String(selected?.position ?? ''))}`} placement="end">
      <DetailFields fields={fields} className="sm:grid-cols-2" />
      {selected && <DetailActions>
        {order && <Link className="inline-flex min-h-11 items-center text-primary hover:underline"
          href={`${orderPath}#order-line-${selected.order_line_id}`}>ردیف سفارش</Link>}
        {canViewOpposite && matches(selected)}
      </DetailActions>}
    </Dialog>
  </>;
}
