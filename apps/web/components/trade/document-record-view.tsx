'use client';
import { detailIcon } from '@/components/ui/detail';
import {useSearchParams} from 'next/navigation';

import { ArchiveDownIcon as ArchiveBoxIcon } from '@solar-icons/react/bold-duotone/archive-down';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';
import { useState } from 'react';

import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useLiveForm } from '@/hooks/use-live-form';
import { useTradeDocument, useTradeDocumentAccess } from '@/hooks/use-trade-documents';
import { useTradeOrder } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import type { TradeDocumentScope } from '@/lib/api/trade-documents';
import { availableMatchQuantity, oppositeDocumentType, tradeDocumentLabel, tradeDocumentPath } from '@/lib/trade-documents';
import { tradeOrderPath, withOrderListPage } from '@/lib/trade-orders';

import { DocumentReturnsPanel } from './document-returns-panel';
import { PurchaseInvoiceMatchingPanel } from './purchase-invoice-matching-panel';
import { TradeDocumentDetail } from './trade-document-detail';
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
  const oppositePath = tradeDocumentPath({ ...scope, documentType: opposite });
  const orderPath = withOrderListPage(`${tradeOrderPath(companyId, kind)}/${orderId}`, listPage);
  const invoice = documentType === 'invoice';
  const Icon = invoice ? ReceiptIcon : ArchiveBoxIcon;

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
    { value: "settlements", label: "تسویه‌ها", content: invoice && document.status==='posted' && can('settlements','view') && can('settlement_adjustments','view') ? <SettlementAdjustmentsPanel invoice={document} partyId={order.counterparty_id} kind={kind} onPosted={()=>{resource.reload();setPostingRevision((value)=>value+1);}}/> : null },
    { value: "promises", label: "وعده‌های پرداخت", content: invoice && document.status==='posted' && kind==='sale' && can('settlements','view') ? <PaymentPromisesPanel invoiceId={document.id} currency={document.currency_code ?? "IRR"}/> : null },
    { value: "commission", label: "پورسانت", content: invoice&&document.status==='posted'&&kind==='sale'&&order.contract_id&&can('journals','view')?<InvoiceCommissionPanel orderId={order.id} invoiceId={document.id}/>:null },
    { value: "matching", label: assetOnly ? 'وضعیت خرید' : 'تطبیق خرید', content: kind==='purchase'&&invoice&&can('purchasing','view')?<PurchaseInvoiceMatchingPanel scope={scope} invoice={document} onWithdrawn={resource.reload}/>:null },
    { value: "cost", label: "بهای خرید", content: kind === 'purchase' && Boolean(document.warehouse_id) && can('journals','view') && can('inventory','view') && can('purchasing','view') && <DocumentPurchaseCost scope={scope} document={document}/> }
  ] : [];

  const canCreateMovement = invoice && !assetOnly && document && document.status !== 'withdrawn' &&
    canViewOpposite && can('inventory', 'create') && can('warehouses', 'view') &&
    document.lines.some(line => Boolean(availableMatchQuantity(line)));
  const canCreateInvoice = !invoice && document && canViewOpposite && can('warehouses', 'view') &&
    can(kind === 'purchase' ? 'purchasing' : 'sales', 'create') &&
    document.lines.some(line => Boolean(availableMatchQuantity(line)));
  const linkedInvoice = !invoice && canViewOpposite && sourceInvoiceId &&
    document?.lines.some(line => line.matches.some(match => match.document_id === sourceInvoiceId));
  const actions = document && order && !error && <>
    {canCreateMovement && <ButtonLink variant="primary" icon={detailIcon('add')}
      href={`${oppositePath}/new?source_document_id=${document.id}`}>
      {kind === 'purchase' ? 'ثبت رسید مرتبط' : 'ثبت حواله مرتبط'}
    </ButtonLink>}
    {canCreateInvoice && <ButtonLink variant="primary" icon={detailIcon('add')}
      href={`${oppositePath}/new?source_document_id=${document.id}`}>ثبت فاکتور مرتبط</ButtonLink>}
    {linkedInvoice && <ButtonLink variant="soft" icon={detailIcon('link')}
      href={withOrderListPage(`${oppositePath}/${sourceInvoiceId}`, listPage)}>فاکتور مرتبط</ButtonLink>}
    <ButtonLink variant="soft" icon={detailIcon('link')} href={orderPath}>گردش سفارش</ButtonLink>
  </>;

  return (
    <>
      <PageHeader icon={<Icon size={24} />} title={label} actions={actions} />
      {(!document && resource.loading) || (!order && orderResource.loading) ? <Panel><SkeletonRows rows={5} /></Panel> : error || !document || !order ? (
        <Panel><ErrorState message={errorMessage(error)} action={
          <Button variant="secondary" onClick={resource.error ? resource.reload : orderResource.reload}>تلاش دوباره</Button>
        } /></Panel>
      ) : (
        <TradeDocumentDetail document={document} order={order} scope={scope} label={label}
          listPage={listPage} canViewOpposite={canViewOpposite && !assetOnly} sections={sections} />
      )}
    </>
  );
}
