'use client';

import {useSearchParams} from 'next/navigation';
import {useResource} from '@/hooks/use-resource';
import {useCompany} from '@/components/workspace/company-access-provider';
import {InvoiceCostFields} from './invoice-cost-fields';

import { ArchiveDownIcon as ArchiveBoxIcon } from '@solar-icons/react/bold-duotone/archive-down';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';

import { Button, ButtonLink } from '@/components/ui/button';
import { DocumentEntryLayout, DocumentEntryLines } from '@/components/ui/document-entry';
import { InvoiceSummary } from './invoice-entry';
import { toPersianDigits } from '@/lib/format';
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
  if (documentType === 'invoice' && !loading && !error && source.data && warehouses.data?.length && (!sourceId || linked.data)) {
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
      ) : warehouses.data.length ? (
        <DocumentForm key={sourceId ?? 'new'} initialSource={linked.data} scope={scope} listPage={listPage}
          order={{ ...source.data, lines: source.data.lines.filter(line => !line.asset_category_id) }} warehouses={warehouses.data} matchingAllowed={canViewOpposite} />
      ) : (
        <Panel className="space-y-3" aria-label="انبار">
          <p className="text-sm text-muted">انبار فعالی در محدودهٔ دسترسی شما نیست.</p>
          <ButtonLink href={`/companies/${companyId}/settings/master-data/warehouse`}>فهرست انبار‌ها</ButtonLink>
        </Panel>
      )}
  </>;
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
  const availableWarehouses = invoice ? warehouses.filter(row => !row.branch_id || row.branch_id === order.branch_id) : warehouses;
  const warehouse = <SelectField id="trade-document-warehouse_id" label="انبار" icon={<BuildingsIcon size={16} />} required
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
  if (invoice) {
    const back = withOrderListPage(`${tradeOrderPath(scope.companyId, scope.kind)}/${scope.orderId}`, listPage);
    return <DocumentEntryLayout icon={<ReceiptIcon size={24} />} title={tradeDocumentLabel(scope.kind, 'invoice')}
      back={back} form={{ id: 'trade-document-form', busy: editor.busy, onSubmit }}>
      <InvoiceSummary subtotal={editor.subtotal} currency={editor.currency} date={editor.date}
        onDate={editor.setDate} prefix="trade-document" error={editor.fieldErrors.document_date} disabled={editor.busy}>
        <div className="min-w-0">
          <p className="text-sm text-muted">{scope.kind === 'purchase' ? 'تأمین‌کننده' : 'مشتری'}</p>
          <p className="wrap-anywhere font-medium">{order.counterparty_name}</p>
        </div>
        {warehouse}
        <FxRateFields prefix="trade-document" currency={editor.currency} rate={editor.rate} setCurrency={editor.setCurrency}
          setRate={editor.setRate} date={journalDateToIso(editor.date)} rateError={editor.fieldErrors.rate_version} inSummary disabled={editor.busy} />
      </InvoiceSummary>
      <DocumentEntryLines id="trade-document-lines" title={`اقلام سفارش (${toPersianDigits(String(rows.length))})`}
        before={<>{matchingStatus}{refresh}</>} error={editor.fieldErrors.lines}
        add={order.lines.length > 1 ? { label: 'افزودن ردیف', onClick: editor.addLine,
          disabled: editor.busy || rows.length >= Math.min(tradeDocumentLimits.lines, order.lines.length) } : undefined}>
        {rows}
      </DocumentEntryLines>
      {scope.kind === 'purchase' && can('inventory', 'create') && <InvoiceCostFields rows={editor.costs} onChange={editor.setCosts}
        supplierId={order.counterparty_id} documentDate={editor.date} errors={editor.fieldErrors} prefix="trade-document" disabled={editor.busy} />}
      <FormMessage>{editor.formError}</FormMessage>
    </DocumentEntryLayout>;
  }
  return (
    <form noValidate onSubmit={onSubmit} className="flex min-w-0 flex-col gap-5" aria-busy={editor.busy}>
      <Panel aria-label="مشخصات سند" className="grid gap-4 sm:grid-cols-2">
        <TextField id="trade-document-document_date" label="تاریخ سند (شمسی)" calendar icon={<CalendarBlankIcon size={16} />} required ltr
          value={editor.date} disabled={editor.busy} error={editor.fieldErrors.document_date}
          onChange={event => editor.setDate(event.target.value)} />
        {warehouse}
      </Panel>
      <Panel className="flex min-w-0 flex-col gap-4" aria-labelledby="trade-document-lines-title">
        <PanelTitle id="trade-document-lines-title" actions={<Button variant="secondary" icon={<PlusIcon aria-hidden size={18} />}
          onClick={editor.addLine} disabled={editor.busy || rows.length >= tradeDocumentLimits.lines}>افزودن ردیف</Button>}>اقلام سفارش</PanelTitle>
        {matchingStatus}
        {rows}
        {refresh}
      </Panel>
      <FormMessage>{editor.formError}</FormMessage>
      <div className="flex justify-end">
        <Button type="submit" busy={editor.busy} busyLabel="در حال ذخیره">ذخیرهٔ پیش‌نویس</Button>
      </div>
    </form>
  );
}
