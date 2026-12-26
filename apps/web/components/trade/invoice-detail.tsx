'use client';

import { AltArrowLeftIcon as CaretLeftIcon } from '@solar-icons/react/linear/alt-arrow-left';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { useState, type ComponentProps, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { DetailActions, DetailFields, DetailIdentity, DetailSummary, detailIcon, type DetailValue } from '@/components/ui/detail';
import { Dialog } from '@/components/ui/dialog';
import { DetailField } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { SectionTabs } from '@/components/ui/section-tabs';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { TradeDocument, TradeDocumentLine, TradeDocumentScope } from '@/lib/api/trade-documents';
import type { Order } from '@/lib/api/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount } from '@/lib/journal-format';
import { tradeDocumentLabel, tradeDocumentPath } from '@/lib/trade-documents';
import { formatOrderAmount, formatOrderQuantity, orderDraftSubtotal, tradeOrderPath, withOrderListPage } from '@/lib/trade-orders';

import { PurchaseAssetUnits } from './purchase-asset-units';
import { DocumentStatusBadge } from './document-status-badge';

type InvoiceProps = {
  invoice: TradeDocument;
  order?: Order;
  label: string;
  scope: TradeDocumentScope;
  listPage: number;
  canViewOpposite?: boolean;
  actions?: ReactNode;
  sections: ComponentProps<typeof SectionTabs>['sections'];
};

function invoiceSubtotal(lines: TradeDocumentLine[]) {
  return lines.length ? orderDraftSubtotal(lines.map(line => ({
    quantity: line.quantity,
    unit_price_irr: line.unit_price_irr ?? '',
  }))) : null;
}

export function InvoiceDetail({ invoice, order, scope, label, listPage, canViewOpposite, actions, sections }: InvoiceProps) {
  const version = toPersianDigits(String(invoice.version));
  const date = formatDate(invoice.document_date);
  const subtotal = invoiceSubtotal(invoice.lines);
  const fields: DetailValue[] = [
    ['نوع فاکتور', label, 'type'],
    ['طرف حساب', order?.counterparty_name ?? '—', 'person'],
    ['تاریخ فاکتور', date, 'date'],
    ['نسخه', version, 'version'],
    ['وضعیت', <DocumentStatusBadge key="status" status={invoice.status} />, 'status'],
  ];
  if (invoice.number) fields.unshift(['شماره فاکتور', <bdi key="number" dir="ltr">{invoice.number}</bdi>, 'reference']);
  if (invoice.warehouse_id) fields.push(['انبار', invoice.warehouse_name, 'warehouse']);
  if (invoice.currency_code) {
    fields.push(['مبلغ ارزی', <bdi key="currency">{invoice.original_currency_amount ? formatOrderQuantity(invoice.original_currency_amount) : '—'} {invoice.currency_code}</bdi>, 'amount']);
    fields.push(['نرخ ارز', invoice.rate_irr ? formatOrderAmount(invoice.rate_irr) : '—', 'amount']);
    if (invoice.rate_source) fields.push(['منبع نرخ', invoice.rate_source, 'source']);
  }

  return (
    <div className="grid min-w-0 gap-4 max-sm:pb-16">
      <DetailSummary label="خلاصهٔ فاکتور" amountLabel="جمع اقلام"
        amount={subtotal ? formatJournalAmount(subtotal, 'IRR') : '—'}
        unit={subtotal ? 'ریال' : undefined}>
        <DetailIdentity reference={invoice.number ?? invoice.id.slice(0, 8)}
          status={<DocumentStatusBadge status={invoice.status} />}
          title={order?.counterparty_name || label} date={date} version={version}
          location={invoice.warehouse_id && <span className="inline-flex items-center gap-1.5">
            {detailIcon('warehouse')}{invoice.warehouse_name}
          </span>} />
      </DetailSummary>
      <Panel className="min-w-0">
        <SectionTabs label={`جزئیات ${label}`} sections={[
          { value: 'lines', label: `اقلام (${toPersianDigits(String(invoice.lines.length))})`, content:
            <InvoiceLines key={`${invoice.id}:${invoice.version}`} invoice={invoice} order={order} scope={scope}
              listPage={listPage} canViewOpposite={canViewOpposite} label={label} /> },
          { value: 'details', label: 'مشخصات ثبت', content: <>
            <DetailFields fields={fields} />
            <dl><DetailField label="شناسهٔ فاکتور" icon={detailIcon('fingerprint')}>
              <bdi dir="ltr" className="font-mono text-xs wrap-anywhere">{invoice.id}</bdi>
            </DetailField></dl>
          </> },
          ...sections,
        ]} />
      </Panel>
      <DetailActions>{actions}</DetailActions>
    </div>
  );
}

function InvoiceLines({ invoice, order, scope, listPage, canViewOpposite, label }: Omit<InvoiceProps, 'sections' | 'actions'>) {
  const { can } = useCompany();
  const [selected, select] = useState<TradeDocumentLine>();
  const { companyId, kind, orderId } = scope;
  const canViewAssets = can('asset_register', 'view') && can('asset_categories', 'view') && can('journals', 'view');
  const orderPath = withOrderListPage(`${tradeOrderPath(companyId, kind)}/${orderId}`, listPage);
  const oppositePath = tradeDocumentPath({ ...scope, documentType: 'movement' });
  const exportPath = `/api/companies/${companyId}/exports/trade/${kind}/orders/${orderId}/documents/invoice/${invoice.id}`;
  const orderLines = new Map(order?.lines.map(line => [line.id, line]));
  const amount = (line: TradeDocumentLine, withUnit = false) => {
    const value = invoiceSubtotal([line]);
    return value ? (withUnit ? formatOrderAmount(value) : formatJournalAmount(value, 'IRR')) : '—';
  };
  const quantity = (line: TradeDocumentLine) => `${formatOrderQuantity(line.quantity)} ${line.unit}`;
  const assetAction = (line: TradeDocumentLine) => line.asset_category_id && (
    invoice.status === 'posted' && canViewAssets
      ? <PurchaseAssetUnits line={line} source={{ companyId, orderId, invoiceId: invoice.id, lineId: line.id }} />
      : <span>دارایی ثابت</span>
  );
  const matches = (line: TradeDocumentLine) => line.matches.map(match =>
    <Link key={match.document_line_id} className="flex min-h-11 items-center gap-2 text-primary hover:underline"
      href={`${withOrderListPage(`${oppositePath}/${match.document_id}`, listPage)}#document-line-${match.document_line_id}`}>
      {tradeDocumentLabel(kind, 'movement')} <bdi dir="ltr" className="font-mono text-xs">{match.document_id.slice(0, 8)}</bdi>
      <span>· {formatOrderQuantity(match.quantity)} {line.unit}</span>
    </Link>
  );
  const fields: DetailValue[] = [];
  if (selected) {
    const original = orderLines.get(selected.order_line_id);
    fields.push(['قلم', selected.item_name, 'type'], ['مقدار', quantity(selected), 'group'],
      ['قیمت واحد', selected.unit_price_irr ? formatOrderAmount(selected.unit_price_irr) : '—', 'amount'], ['مبلغ ردیف', amount(selected, true), 'amount']);
    if (invoice.warehouse_id && !selected.asset_category_id) {
      fields.push(['مقدار سفارش', original ? `${formatOrderQuantity(original.quantity)} ${original.unit}` : '—', 'group'],
        ['قیمت واحد سفارش', formatOrderAmount(selected.order_unit_price_irr), 'amount']);
    }
    if (selected.unit_discount) fields.push(['تخفیف هر واحد', invoice.currency_code
      ? `${formatOrderQuantity(selected.unit_discount)} ${invoice.currency_code}` : formatOrderAmount(selected.unit_discount), 'amount']);
  }

  return <>
    <Table caption={`اقلام ${label}`} stickyFirstColumn searchScope="all" actions={can('reports', 'export') && <>
      <TableDownloadLinks path={`${exportPath}/lines`} label="اقلام" />
      {canViewOpposite && <TableDownloadLinks path={`${exportPath}/matches`} label="تطبیق‌ها" />}
    </>}>
      <THead><tr>
        <TH>قلم</TH>
        <TH className="max-sm:hidden">مقدار</TH>
        <TH type="amount" className="text-end max-md:hidden">قیمت واحد (ریال)</TH>
        <TH type="amount" className="text-end text-primary max-sm:hidden">مبلغ (ریال)</TH>
        {canViewOpposite && <TH className="max-md:hidden">تطبیق پیشنهادی</TH>}
      </tr></THead>
      <tbody>{invoice.lines.map(line => (
        <TR key={line.id} id={`document-line-${line.id}`} detail={() => select(line)}>
          <TD className="sm:min-w-48">
            <Button variant="ghost" className="w-full justify-between px-0 text-start" onClick={() => select(line)}>
              <span className="wrap-anywhere">{line.item_name}</span>
              <CaretLeftIcon size={16} className="shrink-0" />
            </Button>
            <div className="flex flex-wrap items-center justify-between gap-2 sm:hidden">
              <span className="text-muted">{quantity(line)}</span><bdi>{amount(line, true)}</bdi>
            </div>
            {line.asset_category_id && <div className="mt-2">{assetAction(line)}</div>}
          </TD>
          <TD className="whitespace-nowrap max-sm:hidden">{quantity(line)}</TD>
          <TD className="text-end max-md:hidden">{line.unit_price_irr ? formatJournalAmount(line.unit_price_irr, 'IRR') : '—'}</TD>
          <TD className="text-end font-medium text-primary max-sm:hidden">{amount(line)}</TD>
          {canViewOpposite && <TD className="max-md:hidden">{line.asset_category_id ? '—' : line.matches.length ? matches(line) : <span className="text-muted">بدون تطبیق</span>}</TD>}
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
