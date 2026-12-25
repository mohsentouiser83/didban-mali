'use client';

import {useSearchParams} from 'next/navigation';
import {useResource} from '@/hooks/use-resource';
import {useCompany} from '@/components/workspace/company-access-provider';
import {InvoiceCostFields} from './invoice-cost-fields';

import { ArchiveBoxIcon } from '@phosphor-icons/react/dist/csr/BoxArrowDown';
import { BuildingsIcon } from '@phosphor-icons/react/dist/csr/Buildings';
import { CalendarBlankIcon } from '@phosphor-icons/react/dist/csr/CalendarBlank';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { ReceiptIcon } from '@phosphor-icons/react/dist/csr/Receipt';

import { Button, ButtonLink } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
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
import { matchReferences, oppositeDocumentType, tradeDocumentLabel, tradeDocumentLimits } from '@/lib/trade-documents';
import { formatOrderAmount, tradeOrderPath, withOrderListPage } from '@/lib/trade-orders';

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

  return (
    <>
      <PageHeader icon={<Icon size={24} />} title={`پیش‌نویس ${label} جدید`}
        actions={<ButtonLink href={orderPath}>بازگشت به سفارش</ButtonLink>} />
      {source.loading || warehouses.loading || linked.loading ? <Panel><SkeletonRows rows={6} /></Panel> : source.error || warehouses.error || linked.error || (sourceId&&!linked.data) || !source.data || !warehouses.data ? (
        <Panel><ErrorState message={errorMessage(source.error ?? warehouses.error ?? linked.error)} action={
          <Button variant="secondary" onClick={source.error ? source.reload : linked.error ? linked.reload : warehouses.reload}>تلاش دوباره</Button>
        } /></Panel>
      ) : warehouses.data.length ? (
        <DocumentForm key={sourceId??"new"} initialSource={linked.data} scope={scope} listPage={listPage} order={source.data} warehouses={warehouses.data} matchingAllowed={canViewOpposite} />
      ) : (
        <Panel className="space-y-3" aria-label="انبار">
          <p className="text-sm text-muted">انبار فعالی در محدودهٔ دسترسی شما نیست.</p>
          <ButtonLink href={`/companies/${companyId}/settings/master-data/warehouse`}>فهرست انبار‌ها</ButtonLink>
        </Panel>
      )}
    </>
  );
}

function DocumentForm({ scope, listPage, order, warehouses, matchingAllowed,initialSource }: {
  scope: TradeDocumentScope;
  listPage: number;
  order: Order;
  warehouses: MasterRecord[];
  matchingAllowed: boolean;
  initialSource?:TradeDocument|null;
}) {
  const {can}=useCompany();
  const editor = useTradeDocumentEditor(scope, order, listPage,initialSource);
  const invoice = scope.documentType === 'invoice';
  const matching = matchingAllowed && Boolean(editor.warehouse);
  const opposite = useOppositeTradeDocuments(scope, matching ? editor.warehouse : null);
  const references = matchReferences(opposite.data ?? []);
  const options = warehouses.map((warehouse) => ({ value: warehouse.id, label: `${warehouseLabel(warehouses,warehouse.id)} · ${warehouse.code}` }));

  return (
    <form noValidate onSubmit={(event) => editor.onSubmit(event, references)} className="flex min-w-0 flex-col gap-5" aria-busy={editor.busy}>
      <Panel aria-label="مشخصات سند" className="grid gap-4 sm:grid-cols-2">
        <TextField id="trade-document-document_date" label="تاریخ سند (شمسی)" calendar icon={<CalendarBlankIcon size={16} />} required ltr
          value={editor.date} disabled={editor.busy} error={editor.fieldErrors.document_date}
          onChange={(event) => editor.setDate(event.target.value)} />
        <SelectField id="trade-document-warehouse_id" label="انبار" icon={<BuildingsIcon size={16} />} required
          placeholder="انتخاب انبار" value={editor.warehouse} options={options} disabled={editor.busy}
          onChange={(event) => editor.chooseWarehouse(event.target.value)} error={editor.fieldErrors.warehouse_id} />
        {invoice?<FxRateFields prefix="trade-document" currency={editor.currency} rate={editor.rate} setCurrency={editor.setCurrency} setRate={editor.setRate} date={journalDateToIso(editor.date)}/>:null}
        {editor.fieldErrors.rate_version?<FormMessage>{editor.fieldErrors.rate_version}</FormMessage>:null}
      </Panel>
      <Panel className="flex min-w-0 flex-col gap-4" aria-labelledby="trade-document-lines-title">
        <PanelTitle id="trade-document-lines-title" actions={!invoice || order.lines.length > 1 ? (
            <Button variant="secondary" icon={<PlusIcon aria-hidden size={18} />} onClick={editor.addLine}
              disabled={editor.busy || editor.lines.length >= (invoice ? Math.min(tradeDocumentLimits.lines, order.lines.length) : tradeDocumentLimits.lines)}>افزودن ردیف</Button>
          ) : null}>اقلام سفارش</PanelTitle>
        {matching && opposite.loading ? <SkeletonRows rows={1} label="در حال بارگذاری اسناد قابل‌تطبیق" /> : null}
        {matching && opposite.error ? (
          <div className="flex flex-wrap items-center gap-3">
            <FormMessage>بارگذاری اسناد قابل‌تطبیق انجام نشد. {errorMessage(opposite.error)}</FormMessage>
            <Button variant="secondary" onClick={opposite.reload}>تلاش دوباره</Button>
          </div>
        ) : null}
        {editor.lines.map((line, index) => (
          <DocumentLineFields editor={editor} key={line.key} index={index} orderLines={order.lines}
            invoice={invoice} matching={matching} references={references} />
        ))}
        <div className="flex flex-wrap items-center justify-between gap-3">
          {matching && editor.matchCount > 0 && !opposite.loading && !opposite.error ? (
            <Button variant="secondary" disabled={editor.busy} onClick={opposite.reload}>به‌روزرسانی اسناد قابل‌تطبیق</Button>
          ) : null}
          {editor.subtotal !== null ? (
            <p className="ms-auto text-sm font-medium tabular-nums">جمع اقلام <bdi>{formatOrderAmount(editor.subtotal)}</bdi></p>
          ) : null}
        </div>
      </Panel>
      {invoice&&scope.kind==="purchase"&&can("inventory","create")?<InvoiceCostFields rows={editor.costs} onChange={editor.setCosts} supplierId={order.counterparty_id} documentDate={editor.date} errors={editor.fieldErrors} prefix="trade-document" disabled={editor.busy}/>:null}
      <FormMessage>{editor.formError}</FormMessage>
      <div className="flex justify-end">
        <Button type="submit" busy={editor.busy} busyLabel="در حال ذخیره">ذخیرهٔ پیش‌نویس</Button>
      </div>
    </form>
  );
}
