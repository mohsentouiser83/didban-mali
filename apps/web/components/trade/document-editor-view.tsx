'use client';

import { useLayoutEffect } from 'react';
import {useSearchParams} from 'next/navigation';
import {useResource} from '@/hooks/use-resource';
import {useCompany} from '@/components/workspace/company-access-provider';
import {InvoiceCostFields} from './invoice-cost-fields';

import { ArchiveDownIcon as ArchiveBoxIcon } from '@solar-icons/react/bold-duotone/archive-down';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { MovementSummary } from '@/components/inventory/movement-summary';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';

import { Button, ButtonLink } from '@/components/ui/button';
import { DocumentEntryFields, DocumentEntryLayout, DocumentEntryLines } from '@/components/ui/document-entry';
import { InvoiceSummary, InvoiceTotals, type InvoiceLayout } from './invoice-entry';
import { PurchaseVatPreview } from './purchase-vat-preview';
import { toPersianDigits } from '@/lib/format';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useTradeDocumentEditor } from '@/hooks/use-trade-document-editor';
import { useOppositeTradeDocuments, useTradeDocumentAccess, useTradeDocumentWarehouses } from '@/hooks/use-trade-documents';
import { useTradeOrder } from '@/hooks/use-trade-orders';
import { warehouseLabel, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import {tradeDocumentsApi,type TradeDocumentScope,type TradeDocument} from '@/lib/api/trade-documents';
import type { Order } from '@/lib/api/trade-orders';
import { FxRateFields } from './fx-rate-fields';
import { journalDateToIso } from '@/lib/journal-format';
import { matchReferences, oppositeDocumentType, tradeDocumentLabel, tradeDocumentLimits, tradeDocumentPath } from '@/lib/trade-documents';
import { tradeOrderPath, withOrderListPage } from '@/lib/trade-orders';

import { DocumentLineFields } from './document-line-fields';

export function DocumentEditorView({ scope, listPage }: { scope: TradeDocumentScope; listPage: number }) {
  const { companyId, kind, orderId, documentType } = scope;
  const { canViewOpposite } = useTradeDocumentAccess(kind, documentType);
  const source = useTradeOrder(kind, orderId);
  const sourceId=useSearchParams().get("source_document_id");
  const linked=useResource(sourceId&&canViewOpposite?`document-editor-source:${companyId}:${kind}:${orderId}:${sourceId}`:null,signal=>tradeDocumentsApi.get({...scope,documentType:oppositeDocumentType(documentType)},sourceId!,signal));
  const warehouses = useTradeDocumentWarehouses(companyId);
  const label = tradeDocumentLabel(kind, documentType);
  const Icon = documentType === 'invoice' ? ReceiptIcon : ArchiveBoxIcon;
  const orderPath = withOrderListPage(`${tradeOrderPath(companyId, kind)}/${orderId}`, listPage);

  const loading = source.loading || warehouses.loading || linked.loading;
  const error = source.error ?? warehouses.error ?? linked.error;
  if (!loading && !error && source.data && warehouses.data?.length && (!sourceId || linked.data)) {
    return <DocumentForm key={sourceId ?? 'new'} initialSource={linked.data} scope={scope} listPage={listPage}
      order={{ ...source.data, lines: source.data.lines.filter(line => !line.asset_category_id) }} warehouses={warehouses.data} matchingAllowed={canViewOpposite} />;
  }
  return <>
    <PageHeader icon={<Icon size={24} />} title={`پیش‌نویس ${label} جدید`}
      actions={<ButtonLink href={orderPath} variant={documentType === 'invoice' ? 'cancel' : 'secondary'}>
        {documentType === 'invoice' ? 'انصراف' : 'بازگشت به سفارش'}
      </ButtonLink>} />
    {loading ? <Panel><SkeletonRows rows={6} /></Panel>
      : error || !source.data || !warehouses.data || (sourceId && !linked.data) ? (
        <Panel><ErrorState message={errorMessage(error)} action={
          <Button variant="secondary" onClick={source.error ? source.reload : linked.error ? linked.reload : warehouses.reload}>تلاش دوباره</Button>
        } /></Panel>
      ) : (
        <Panel className="space-y-3" aria-label="انبار">
          <p className="text-sm text-muted">انبار فعالی در محدودهٔ دسترسی شما نیست.</p>
          <ButtonLink href={`/companies/${companyId}/settings/master-data/warehouse`}>فهرست انبار‌ها</ButtonLink>
        </Panel>
      )}
  </>;
}

export function DocumentForm({ scope, listPage, order, warehouses, matchingAllowed, initialSource, layout, onBusy, onEdited, embedded = false }: {
  scope: TradeDocumentScope;
  listPage: number;
  order: Order;
  warehouses: MasterRecord[];
  matchingAllowed: boolean;
  initialSource?:TradeDocument|null;
  layout?: InvoiceLayout;
  embedded?: boolean;
  onBusy?: (busy: boolean) => void;
  onEdited?: (edited: boolean) => void;
}) {
  const {can}=useCompany();
  const prefix = layout ? `linked-${scope.kind}` : 'trade-document';
  const editor = useTradeDocumentEditor(scope, order, listPage, initialSource, prefix);
  useLayoutEffect(() => {
    onEdited?.(editor.edited);
  }, [editor.edited, onEdited]);
  useLayoutEffect(() => {
    if (!editor.busy || !onBusy) return;
    onBusy(true);
    return () => onBusy(false);
  }, [editor.busy, onBusy]);
  const invoice = scope.documentType === 'invoice';
  const matching = matchingAllowed && Boolean(editor.warehouse);
  const opposite = useOppositeTradeDocuments(scope, matching ? editor.warehouse : null);
  const references = matchReferences(opposite.data ?? []);
  const availableWarehouses = invoice ? warehouses.filter(row => !row.branch_id || row.branch_id === order.branch_id) : warehouses;
  const warehouse = <SelectField id={prefix + '-warehouse_id'} label="انبار" icon={<BuildingsIcon size={16} />} required
    hint={invoice && !availableWarehouses.length ? 'در شعبهٔ سفارش انبار فعالی در دسترس نیست.' : undefined}
    placeholder="انتخاب انبار" value={editor.warehouse}
    options={availableWarehouses.map(row => ({ value: row.id, label: `${warehouseLabel(warehouses, row.id)} · ${row.code}` }))} disabled={editor.busy}
    onChange={event => editor.chooseWarehouse(event.target.value)} error={editor.fieldErrors.warehouse_id} />;
  const matchingStatus = <>
    {matching && opposite.loading && <SkeletonRows rows={1} label="در حال بارگذاری اسناد قابل‌تطبیق" />}
    {matching && opposite.error && <div className="flex flex-wrap items-center gap-3">
      <FormMessage>بارگذاری اسناد قابل‌تطبیق انجام نشد. {errorMessage(opposite.error)}</FormMessage>
      <Button variant="secondary" onClick={opposite.reload}>تلاش دوباره</Button>
    </div>}
  </>;
  const rows = editor.lines.map((line, index) => (
    <DocumentLineFields editor={editor} key={line.key} index={index} orderLines={order.lines}
      invoice={invoice} matching={matching} references={references} />
  ));
  const refresh = matching && editor.matchCount > 0 && !opposite.loading && !opposite.error &&
    <Button className="self-start" variant="secondary" disabled={editor.busy} onClick={opposite.reload}>به‌روزرسانی اسناد قابل‌تطبیق</Button>;
  const onSubmit = (event: React.FormEvent<HTMLFormElement>) => editor.onSubmit(event, references);
  const back = withOrderListPage(`${tradeOrderPath(scope.companyId, scope.kind)}/${scope.orderId}`, listPage);
  const form = { id: prefix + '-form', busy: editor.busy, onSubmit };
  if (invoice) {
    const summary = scope.kind === 'purchase'
      ? <PurchaseVatPreview companyId={scope.companyId} date={editor.date} currency={editor.currency}
          subtotal={editor.subtotal} costs={editor.costs} allowed={can('tax', 'view')}
          lines={editor.lines.map(line => ({
            itemId: order.lines.find(item => item.id === line.order_line_id)?.item_id ?? '',
            quantity: line.quantity, price: line.unit_price_irr, discount: '',
          }))} />
      : <InvoiceTotals subtotal={editor.subtotal} currency={editor.currency}>
          <p className="text-xs text-muted">مالیات و مبلغ نهایی در بررسی فاکتور مشخص می‌شود.</p>
        </InvoiceTotals>;
    return <DocumentEntryLayout icon={<ReceiptIcon size={24} />} title={tradeDocumentLabel(scope.kind, 'invoice')}
      back={back} {...layout} form={form} summary={summary}>
      <InvoiceSummary date={editor.date}
        onDate={editor.setDate} prefix={prefix} error={editor.fieldErrors.document_date} disabled={editor.busy}>
        {!layout && <div className="min-w-0">
          <p className="text-sm text-muted">{scope.kind === 'purchase' ? 'تأمین‌کننده' : 'مشتری'}</p>
          <p className="wrap-anywhere font-medium">{order.counterparty_name}</p>
        </div>}
        {warehouse}
        <FxRateFields prefix={prefix} currency={editor.currency} rate={editor.rate} setCurrency={editor.setCurrency}
          setRate={editor.setRate} date={journalDateToIso(editor.date)} rateError={editor.fieldErrors.rate_version} inSummary disabled={editor.busy} />
      </InvoiceSummary>
      <DocumentEntryLines id={prefix + '-lines'} title={`اقلام سفارش (${toPersianDigits(String(rows.length))})`}
        before={<>{matchingStatus}{refresh}</>} error={editor.fieldErrors.lines}
        add={order.lines.length > 1 ? { label: 'افزودن ردیف', onClick: editor.addLine,
          disabled: editor.busy || rows.length >= Math.min(tradeDocumentLimits.lines, order.lines.length) } : undefined}>
        {rows}
      </DocumentEntryLines>
      {scope.kind === 'purchase' && can('inventory', 'create') && <InvoiceCostFields rows={editor.costs} onChange={editor.setCosts}
        supplierId={order.counterparty_id} documentDate={editor.date} errors={editor.fieldErrors} prefix={prefix} disabled={editor.busy} />}
      <FormMessage>{editor.formError}</FormMessage>
    </DocumentEntryLayout>;
  }
  const label = tradeDocumentLabel(scope.kind, 'movement');
  const party = scope.kind === 'purchase' ? 'تأمین‌کننده' : 'مشتری';
  const dateLabel = scope.kind === 'purchase' ? 'تاریخ رسید' : 'تاریخ حواله';
  const sourcePath = initialSource && withOrderListPage(`${tradeDocumentPath({ ...scope, documentType: 'invoice' })}/${initialSource.id}`, listPage);
  const lines = editor.lines.map(line => ({
    quantity: line.quantity,
    unit: order.lines.find(item => item.id === line.order_line_id)?.unit,
  }));
  return (
    <DocumentEntryLayout title={embedded ? undefined : `پیش‌نویس ${label} جدید`} icon={<ArchiveBoxIcon size={24} />}
      back={embedded ? undefined : sourcePath || back} form={form} embedded={embedded}
      summaryLabel={`خلاصهٔ ${label}`} summary={<MovementSummary lines={lines} />}>
      <Panel aria-label={`مشخصات ${label}`} className="@container">
        <DocumentEntryFields className="gap-3 @min-[38rem]:grid-cols-[10.5rem_minmax(0,1fr)_minmax(0,1fr)]">
          <TextField id={prefix + '-document_date'} label={dateLabel} calendar icon={<CalendarBlankIcon size={18} />} required ltr
            value={editor.date} disabled={editor.busy} error={editor.fieldErrors.document_date}
            onChange={event => editor.setDate(event.target.value)} />
          {!embedded && <div className="min-w-0">
            <p className="text-sm text-muted">{party}</p>
            <p className="mt-2 wrap-anywhere font-medium">{order.counterparty_name}</p>
          </div>}
          {warehouse}
          {!embedded && initialSource && sourcePath && <Link className="col-span-full inline-flex min-h-11 items-center gap-2 text-sm text-primary hover:underline"
            href={sourcePath}>
            {tradeDocumentLabel(scope.kind, 'invoice')}
            <bdi dir="ltr" className="font-mono">{initialSource.number ?? initialSource.id.slice(0, 8)}</bdi>
          </Link>}
        </DocumentEntryFields>
      </Panel>
      <DocumentEntryLines id={prefix + '-lines'} title={`اقلام ${label} (${toPersianDigits(String(rows.length))})`}
        before={<>{matchingStatus}{refresh}</>} error={editor.fieldErrors.lines}
        add={{ label: 'افزودن ردیف', onClick: editor.addLine, disabled: editor.busy || rows.length >= tradeDocumentLimits.lines }}>
        {rows}
      </DocumentEntryLines>
      <FormMessage>{editor.formError}</FormMessage>
    </DocumentEntryLayout>
  );
}
