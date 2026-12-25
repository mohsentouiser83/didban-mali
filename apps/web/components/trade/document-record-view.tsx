'use client';

import { SectionTabs } from '@/components/ui/section-tabs';

import {useSearchParams} from 'next/navigation';

import { ArchiveBoxIcon } from '@phosphor-icons/react/dist/csr/BoxArrowDown';
import { ReceiptIcon } from '@phosphor-icons/react/dist/csr/Receipt';
import Link from 'next/link';
import { useState } from 'react';

import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useTradeDocument, useTradeDocumentAccess } from '@/hooks/use-trade-documents';
import { useTradeOrder } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import type { TradeDocumentScope } from '@/lib/api/trade-documents';
import { formatDate, toPersianDigits } from '@/lib/format';
import { availableMatchQuantity, oppositeDocumentType, tradeDocumentLabel, tradeDocumentPath } from '@/lib/trade-documents';
import { formatOrderAmount, formatOrderQuantity, tradeOrderPath, withOrderListPage } from '@/lib/trade-orders';

import { DocumentReturnsPanel } from './document-returns-panel';
import { PurchaseInvoiceMatchingPanel } from './purchase-invoice-matching-panel';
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

  if (kind==='purchase'&&invoice&&document&&document.warehouse_id===null) return <ServiceInvoiceDetail orderId={orderId} invoiceId={documentId}/>;

  return (
    <>
      <PageHeader icon={<Icon size={24} />} title={label}
        actions={<>
          {!invoice&&sourceInvoiceId&&document?.lines.some(line=>line.matches.some(match=>match.document_id===sourceInvoiceId))?<ButtonLink href={`${oppositePath}/${sourceInvoiceId}`}>بازگشت به فاکتور</ButtonLink>:null}
          <ButtonLink href={orderPath}>گردش سفارش</ButtonLink>
        </>} />
      {(!document && resource.loading) || (!order && orderResource.loading) ? <Panel><SkeletonRows rows={5} /></Panel> : error || !document || !order ? (
        <Panel><ErrorState message={errorMessage(error)} action={
          <Button variant="secondary" onClick={resource.error ? resource.reload : orderResource.reload}>تلاش دوباره</Button>
        } /></Panel>
      ) : (
        <>
          <Panel className="space-y-4" aria-label={`مشخصات ${label}`}>
            <div className="flex flex-wrap items-center gap-2">
              <DocumentStatusBadge status={document.status} />
              <span className="text-sm text-muted">نسخهٔ {toPersianDigits(String(document.version))}</span>
            </div>
            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              {document.number && <div><dt className="text-muted">شماره سند</dt><dd><bdi dir="ltr">{document.number}</bdi></dd></div>}
              <div><dt className="text-muted">تاریخ</dt><dd>{formatDate(document.document_date)}</dd></div>
              <div><dt className="text-muted">انبار</dt><dd className="wrap-anywhere">{document.warehouse_name}</dd></div>
              {document.currency_code?<div><dt className="text-muted">مبلغ و نرخ ارز</dt><dd><bdi>{document.original_currency_amount} {document.currency_code}</bdi> · {document.rate_irr} ریال · {document.rate_source}</dd></div>:null}
              <div className="sm:col-span-2">
                <dt className="text-muted">شناسهٔ {document.status === 'posted' ? label : 'پیش‌نویس'}</dt>
                <dd className="wrap-anywhere font-mono"><bdi dir="ltr">{document.id}</bdi></dd>
              </div>
            </dl>
          </Panel>
          {invoice&&document.status!=='withdrawn'&&canViewOpposite&&can('inventory','create')&&can('warehouses','view')&&document.lines.some(line=>Boolean(availableMatchQuantity(line)))?<Panel className="flex flex-wrap items-center justify-between gap-3"><PanelTitle>{kind==='purchase'?'رسید مرتبط فاکتور':'حواله مرتبط فاکتور'}</PanelTitle><ButtonLink variant="primary" href={`${oppositePath}/new?source_document_id=${document.id}`}>{kind==='purchase'?'ثبت رسید مرتبط':'ثبت حواله مرتبط'}</ButtonLink></Panel>:null}
          <SectionTabs label="جزئیات سند تجاری" sections={[
            { value: "lines", label: "اقلام", content: <TableToolbarScope><Panel className="flex min-w-0 flex-col gap-4" aria-labelledby="trade-document-lines">
              <PanelTitle id="trade-document-lines">اقلام {label}</PanelTitle>
              {can('reports','export') && <TableExchange><TableDownloadLinks path={`/api/companies/${companyId}/exports/trade/${kind}/orders/${orderId}/documents/${documentType}/${documentId}/lines`} label="اقلام"/>{canViewOpposite && <TableDownloadLinks path={`/api/companies/${companyId}/exports/trade/${kind}/orders/${orderId}/documents/${documentType}/${documentId}/matches`} label="تطبیق‌ها"/>}</TableExchange>}
              <Table caption={`مقدار و تطبیق پیشنهادی اقلام ${label}`}>
              <THead><tr>
                <TH>ردیف سفارش</TH><TH>مقدار سفارش</TH><TH>{document.status === 'posted' ? 'مقدار ثبت‌شده' : 'مقدار پیش‌نویس'}</TH>
                {invoice ? <><TH className="text-end">قیمت واحد سفارش</TH><TH className="text-end">{document.lines.some(line => line.unit_discount) ? 'قیمت خالص واحد فاکتور' : 'قیمت واحد فاکتور'}</TH></> : null}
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
                      {invoice ? <>
                        <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.order_unit_price_irr)}</TD>
                        <TD className="whitespace-nowrap text-end">{line.unit_price_irr !== null ? formatOrderAmount(line.unit_price_irr) : '—'}
                          {line.unit_discount ? <p className="text-xs text-muted">تخفیف هر واحد {document.currency_code
                            ? `${formatOrderQuantity(line.unit_discount)} ${document.currency_code}`
                            : formatOrderAmount(line.unit_discount)}</p> : null}
                        </TD>
                      </> : null}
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
            { value: "posting", label: "ثبت حسابداری", content: company.profile === 'commercial' && can('journals','view') && ((kind === 'purchase' && documentType === 'movement') || (can('inventory','view') && (kind === 'sale' || document.status !== 'withdrawn'))) && (<>{kind === 'purchase' && documentType === 'movement' ? (
              <ReceiptPostingPanel scope={scope} receipt={document} onPosted={resource.reload} />
              ) : null}{kind === 'purchase' && documentType === 'invoice' && document.status!=='withdrawn' ? (
              <PurchaseInvoicePostingPanel key={postingRevision} scope={scope} invoice={document} listPage={listPage} onPosted={resource.reload} />
              ) : null}{kind === 'sale' && documentType === 'movement' ? (
              <SaleDispatchPostingPanel scope={scope} dispatch={document} listPage={listPage} onPosted={resource.reload} />
              ) : null}{kind === 'sale' && documentType === 'invoice' ? (
              <SaleInvoicePostingPanel key={postingRevision} scope={scope} invoice={document} listPage={listPage} onPosted={resource.reload} />
              ) : null}</>) },
            { value: "tax", label: "مالیات", content: invoice&&document.status!=='withdrawn'&&can('tax','view')&&can('journals','view')&&<InvoiceVatPanel scope={scope} invoice={document} revision={postingRevision}/> },
            { value: "returns", label: "برگشت‌ها", content: invoice && document.status==='posted' ? <DocumentReturnsPanel scope={scope} invoice={document} onPosted={() => { resource.reload(); setPostingRevision((value) => value + 1); }} /> : null },
            { value: "settlements", label: "تسویه‌ها", content: invoice && document.status==='posted' && can('settlements','view') ? <SettlementAdjustmentsPanel invoiceId={document.id} partyId={order.counterparty_id} kind={kind} onPosted={()=>{resource.reload();setPostingRevision((value)=>value+1);}}/> : null },
            { value: "promises", label: "وعده‌های پرداخت", content: invoice && document.status==='posted' && kind==='sale' && can('settlements','view') ? <PaymentPromisesPanel invoiceId={document.id}/> : null },
            { value: "commission", label: "پورسانت", content: invoice&&document.status==='posted'&&kind==='sale'&&order.contract_id&&can('journals','view')?<InvoiceCommissionPanel orderId={order.id} invoiceId={document.id}/>:null },
            { value: "matching", label: "تطبیق خرید", content: kind==='purchase'&&invoice&&can('purchasing','view')?<PurchaseInvoiceMatchingPanel scope={scope} invoice={document} onWithdrawn={resource.reload}/>:null },
            { value: "cost", label: "بهای خرید", content: kind === 'purchase' && Boolean(document.warehouse_id) && can('journals','view') && can('inventory','view') && can('purchasing','view') && <DocumentPurchaseCost scope={scope} document={document}/> }
          ]}/>

        </>
      )}
    </>
  );
}
