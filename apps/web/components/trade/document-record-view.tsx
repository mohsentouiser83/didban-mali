'use client';
import { DetailField } from '@/components/ui/field';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { SectionTabs } from '@/components/ui/section-tabs';

import {useSearchParams} from 'next/navigation';

import { ArchiveDownIcon as ArchiveBoxIcon } from '@solar-icons/react/bold-duotone/archive-down';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { useState } from 'react';

import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useLiveForm } from '@/hooks/use-live-form';
import { useTradeDocument, useTradeDocumentAccess } from '@/hooks/use-trade-documents';
import { useTradeOrder } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import type { TradeDocumentScope } from '@/lib/api/trade-documents';
import { formatDate, toPersianDigits } from '@/lib/format';
import { availableMatchQuantity, oppositeDocumentType, tradeDocumentLabel, tradeDocumentPath } from '@/lib/trade-documents';
import { formatOrderQuantity, tradeOrderPath, withOrderListPage } from '@/lib/trade-orders';

import { DocumentReturnsPanel } from './document-returns-panel';
import { PurchaseInvoiceMatchingPanel } from './purchase-invoice-matching-panel';
import { InvoiceDetail } from './invoice-detail';
import { DocumentStatusBadge } from './document-status-badge';
import { PurchaseInvoicePostingPanel } from './purchase-invoice-posting-panel';
import { ReceiptPostingPanel } from './receipt-posting-panel';
import { SaleDispatchPostingPanel } from './sale-dispatch-posting-panel';
import { useCompany } from '@/components/workspace/company-access-provider';
import { InvoiceCommissionPanel } from './commission-panels';
import { PaymentPromisesPanel } from './payment-promises-panel';
import { SettlementAdjustmentsPanel } from './settlement-adjustments-panel';
import { ServiceInvoiceDetail } from './service-invoice-view';
import { DocumentPurchaseCost } from './document-purchase-cost';
import { InvoiceVatPanel } from '@/components/tax/invoice-vat-panel';
import { SaleInvoicePostingPanel } from './sale-invoice-posting-panel';

export function DocumentRecordView({ scope, documentId, listPage }: { scope: TradeDocumentScope; documentId: string; listPage: number }) {
  const { companyId, kind, orderId, documentType } = scope;
  const {company,can}=useCompany();
  const sourceInvoiceId=useSearchParams().get("source_invoice_id");
  const { canViewOpposite } = useTradeDocumentAccess(kind, documentType);
  const resource = useTradeDocument(scope, documentId);
  const [postingRevision, setPostingRevision] = useState(0);
  const orderResource = useTradeOrder(kind, orderId);
  const document = resource.data;
  const order = orderResource.data;
  const error = resource.error ?? orderResource.error;
  const label = tradeDocumentLabel(kind, documentType);
  const opposite = oppositeDocumentType(documentType);
  const oppositeLabel = tradeDocumentLabel(kind, opposite);
  const oppositePath = tradeDocumentPath({ ...scope, documentType: opposite });
  const orderPath = withOrderListPage(`${tradeOrderPath(companyId, kind)}/${orderId}`, listPage);
  const invoice = documentType === 'invoice';
  const Icon = invoice ? ReceiptIcon : ArchiveBoxIcon;
  const orderLines = new Map((order?.lines ?? []).map((line) => [line.id, line]));

  useLiveForm(invoice && !!document && !!order && !error, resource.loading || orderResource.loading, command => {
    if (!order || !document || !/^(?:ثبت )?(?:دریافت|پرداخت)(?: این فاکتور| مرتبط| برای این فاکتور)$/.test(command)) return;
    if (document.status !== 'posted') return { text: 'ابتدا وضعیت ثبت فاکتور را بررسی کنید.' };
    const direction = kind === 'sale' ? 'receipt' : 'payment';
    if (command.includes('دریافت') !== (direction === 'receipt')) return { text: 'نوع تسویه را با فاکتور تطبیق دهید.' };
    return { text: '', open: { kind: direction, party: order.counterparty_id, order: order.id, branch: order.branch_id ?? '' } };
  });
  const assetOnly = kind === 'purchase' && invoice && document?.lines.every(line => line.asset_category_id);
  if (kind==='purchase'&&invoice&&document&&document.warehouse_id===null&&!assetOnly) return <ServiceInvoiceDetail orderId={orderId} invoiceId={documentId}/>;

  const canViewPosting = company.profile === 'commercial' && can('journals', 'view') &&
    ((kind === 'purchase' && !invoice) || ((assetOnly || can('inventory', 'view')) && (kind === 'sale' || document?.status !== 'withdrawn')));
  const sections = document && order ? [
    { value: 'posting', label: 'ثبت حسابداری', content: canViewPosting && <>
      {kind === 'purchase' && !invoice && <ReceiptPostingPanel scope={scope} receipt={document} onPosted={resource.reload} />}
      {kind === 'purchase' && invoice && <PurchaseInvoicePostingPanel key={postingRevision} scope={scope} invoice={document} listPage={listPage} onPosted={resource.reload} />}
      {kind === 'sale' && !invoice && <SaleDispatchPostingPanel scope={scope} dispatch={document} listPage={listPage} onPosted={resource.reload} />}
      {kind === 'sale' && invoice && <SaleInvoicePostingPanel key={postingRevision} scope={scope} invoice={document} listPage={listPage} onPosted={resource.reload} />}
    </> },
    { value: "tax", label: "مالیات", content: invoice&&document.status!=='withdrawn'&&can('tax','view')&&can('journals','view')&&<InvoiceVatPanel scope={scope} invoice={document} revision={postingRevision}/> },
    { value: "returns", label: "برگشت‌ها", content: !assetOnly && invoice && document.status==='posted' ? <DocumentReturnsPanel scope={scope} invoice={document} onPosted={() => { resource.reload(); setPostingRevision((value) => value + 1); }} /> : null },
    { value: "settlements", label: "تسویه‌ها", content: invoice && document.status==='posted' && can('settlements','view') ? <SettlementAdjustmentsPanel invoiceId={document.id} partyId={order.counterparty_id} kind={kind} onPosted={()=>{resource.reload();setPostingRevision((value)=>value+1);}}/> : null },
    { value: "promises", label: "وعده‌های پرداخت", content: invoice && document.status==='posted' && kind==='sale' && can('settlements','view') ? <PaymentPromisesPanel invoiceId={document.id}/> : null },
    { value: "commission", label: "پورسانت", content: invoice&&document.status==='posted'&&kind==='sale'&&order.contract_id&&can('journals','view')?<InvoiceCommissionPanel orderId={order.id} invoiceId={document.id}/>:null },
    { value: "matching", label: assetOnly ? 'وضعیت خرید' : 'تطبیق خرید', content: kind==='purchase'&&invoice&&can('purchasing','view')?<PurchaseInvoiceMatchingPanel scope={scope} invoice={document} onWithdrawn={resource.reload}/>:null },
    { value: "cost", label: "بهای خرید", content: kind === 'purchase' && Boolean(document.warehouse_id) && can('journals','view') && can('inventory','view') && can('purchasing','view') && <DocumentPurchaseCost scope={scope} document={document}/> }
  ] : [];

  return (
    <>
      <PageHeader icon={<Icon size={24} />} title={label} />
      {(!document && resource.loading) || (!order && orderResource.loading) ? <Panel><SkeletonRows rows={5} /></Panel> : error || !document || !order ? (
        <Panel><ErrorState message={errorMessage(error)} action={
          <Button variant="secondary" onClick={resource.error ? resource.reload : orderResource.reload}>تلاش دوباره</Button>
        } /></Panel>
      ) : (
        <>
          {invoice ? <InvoiceDetail invoice={document} order={order} scope={scope} label={label}
            listPage={listPage} canViewOpposite={canViewOpposite && !assetOnly} actions={<>
              {document.status!=='withdrawn'&&canViewOpposite&&can('inventory','create')&&can('warehouses','view')&&document.lines.some(line=>Boolean(availableMatchQuantity(line)))?<ButtonLink variant="primary" icon={detailIcon('add')} href={`${oppositePath}/new?source_document_id=${document.id}`}>{kind==='purchase'?'ثبت رسید مرتبط':'ثبت حواله مرتبط'}</ButtonLink>:null}
              <ButtonLink variant="soft" icon={detailIcon('link')} href={orderPath}>گردش سفارش</ButtonLink>
            </>} sections={sections} /> : <>
          <Panel className="space-y-4" aria-label={`مشخصات ${label}`}>
            <div className="flex flex-wrap items-center gap-2">
              <DocumentStatusBadge status={document.status} />
              <span className="text-sm text-muted">نسخهٔ {toPersianDigits(String(document.version))}</span>
            </div>
            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              {document.number && <DetailField label="شماره سند" icon={detailIcon('reference')}><bdi dir="ltr">{document.number}</bdi></DetailField>}
              <DetailField label="تاریخ" icon={detailIcon('date')}>{formatDate(document.document_date)}</DetailField>
              <DetailField label="انبار" icon={detailIcon('warehouse')}>{document.warehouse_name}</DetailField>
              {document.currency_code?<DetailField label="مبلغ و نرخ ارز" icon={detailIcon('amount')}><bdi>{document.original_currency_amount} {document.currency_code}</bdi> · {document.rate_irr} ریال · {document.rate_source}</DetailField>:null}
              <DetailField className="col-span-full" label={`شناسهٔ ${document.status === 'posted' ? label : 'پیش‌نویس'}`} icon={detailIcon('fingerprint')}>
                <bdi dir="ltr" className="font-mono text-xs">{document.id}</bdi>
              </DetailField>
            </dl>
            <DetailActions>
              {sourceInvoiceId&&document?.lines.some(line=>line.matches.some(match=>match.document_id===sourceInvoiceId))?<ButtonLink variant="soft" icon={detailIcon('link')} href={`${oppositePath}/${sourceInvoiceId}`}>فاکتور مرتبط</ButtonLink>:null}
              <ButtonLink variant="soft" icon={detailIcon('link')} href={orderPath}>گردش سفارش</ButtonLink>
            </DetailActions>
          </Panel>
          <SectionTabs label="جزئیات سند تجاری" sections={[
            { value: "lines", label: "اقلام", content: <TableToolbarScope><Panel className="flex min-w-0 flex-col gap-4" aria-labelledby="trade-document-lines">
              <PanelTitle id="trade-document-lines">اقلام {label}</PanelTitle>
              {can('reports','export') && <TableExchange><TableDownloadLinks path={`/api/companies/${companyId}/exports/trade/${kind}/orders/${orderId}/documents/${documentType}/${documentId}/lines`} label="اقلام"/>{canViewOpposite && <TableDownloadLinks path={`/api/companies/${companyId}/exports/trade/${kind}/orders/${orderId}/documents/${documentType}/${documentId}/matches`} label="تطبیق‌ها"/>}</TableExchange>}
              <Table caption={`مقدار و تطبیق پیشنهادی اقلام ${label}`}>
              <THead><tr>
                <TH>ردیف سفارش</TH><TH>مقدار سفارش</TH><TH>{document.status === 'posted' ? 'مقدار ثبت‌شده' : 'مقدار پیش‌نویس'}</TH>
                {canViewOpposite ? <TH>تطبیق پیشنهادی</TH> : null}
              </tr></THead>
              <tbody>
                {document.lines.map((line) => {
                  const orderLine = orderLines.get(line.order_line_id);
                  return (
                    <TR key={line.id} id={`document-line-${line.id}`}>
                      <TD>
                        <Link className="inline-flex min-h-11 items-center gap-2 text-primary hover:underline"
                          href={`${orderPath}#order-line-${line.order_line_id}`}>
                          {line.item_name} {orderLine ? `· ردیف ${toPersianDigits(String(orderLine.position))}` : ''}
                        </Link>
                      </TD>
                      <TD className="whitespace-nowrap">{orderLine ? `${formatOrderQuantity(orderLine.quantity)} ${orderLine.unit}` : '—'}</TD>
                      <TD className="whitespace-nowrap">{formatOrderQuantity(line.quantity)} {line.unit}</TD>
                      {canViewOpposite ? <TD>{line.matches.length ? (
                        <ul className="flex flex-col">
                          {line.matches.map((match) => (
                            <li key={match.document_line_id}>
                              <Link className="inline-flex min-h-11 items-center gap-2 whitespace-nowrap text-primary hover:underline"
                                href={`${withOrderListPage(`${oppositePath}/${match.document_id}`, listPage)}#document-line-${match.document_line_id}`}>
                                {oppositeLabel} <bdi dir="ltr" className="font-mono text-xs">{match.document_id.slice(0, 8)}</bdi>
                                <span>· {formatOrderQuantity(match.quantity)} {line.unit}</span>
                              </Link>
                            </li>
                          ))}
                        </ul>
                      ) : <span className="whitespace-nowrap text-muted">بدون تطبیق</span>}</TD> : null}
                    </TR>
                  );
                })}
              </tbody>
              </Table>
              </Panel></TableToolbarScope> },
            ...sections,
          ]}/>
          </>}

        </>
      )}
    </>
  );
}
