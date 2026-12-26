'use client';

import { useState } from 'react';
import { DocumentForm } from '@/components/trade/document-editor-view';
import { ReferenceField } from '@/components/trade/reference-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/dialog';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useOppositeTradeDocuments, useTradeDocumentAccess, useTradeDocumentWarehouses } from '@/hooks/use-trade-documents';
import { usePartyOrders, useTradeOrder } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import type { OrderKind } from '@/lib/api/trade-orders';
import { formatDate } from '@/lib/format';
import { availableMatchQuantity, tradeDocumentReference } from '@/lib/trade-documents';
import { tradeOrderKind, tradeOrderPath } from '@/lib/trade-orders';

type Selection = { party: string; order: string; invoice: string };

export function TradeMovementWorkflow({ kind, busy, onBusy }: {
  kind: OrderKind;
  busy: boolean;
  onBusy: (busy: boolean) => void;
}) {
  const { company: { company_id: id }, can } = useCompany();
  const { canView, canCreate, canViewOpposite } = useTradeDocumentAccess(kind, 'movement');
  const [selection, setSelection] = useState<Selection>({ party: '', order: '', invoice: '' });
  const [pending, setPending] = useState<Selection>();
  const [edited, setEdited] = useState(false);
  const party = can('counterparties', 'view') ? selection.party : null;
  const orders = usePartyOrders(kind, canCreate ? party : '');
  const choices = orders.data ?? [];
  const orderId = selection.order || (choices.length === 1 ? choices[0].id : '');
  const scope = { companyId: id, orderId, kind, documentType: 'movement' as const };
  const invoices = useOppositeTradeDocuments(scope, null, canViewOpposite && canCreate);
  const order = useTradeOrder(kind, canCreate ? orderId : '');
  const warehouses = useTradeDocumentWarehouses(id, canCreate && Boolean(orderId));
  const documents = (invoices.data ?? []).filter(row => row.status !== 'withdrawn' && row.warehouse_id
    && row.lines.some(line => Boolean(availableMatchQuantity(line))));
  const source = documents.find(row => row.id === selection.invoice);
  const lines = order.data?.lines.filter(line => !line.asset_category_id) ?? [];
  const resources = [orders, invoices, order, warehouses];
  const failed = resources.find(resource => resource.error);
  const loading = resources.some(resource => resource.loading);
  const ready = order.data && lines.length > 0 && warehouses.data?.length && !failed && !loading;

  function select(next: Selection) {
    if (busy) return;
    if (edited) setPending(next);
    else setSelection(next);
  }

  if (!canView) return <EmptyState title="دسترسی مشاهدهٔ سفارش لازم است." />;
  if (!canCreate) return <ButtonLink href={tradeOrderPath(id, kind)}>مشاهدهٔ سفارش‌های {tradeOrderKind[kind].title}</ButtonLink>;
  return <>
    <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
      {party !== null && <ReferenceField id="movement-party" kind="counterparty" label={tradeOrderKind[kind].party}
        required value={party} placeholder="انتخاب" disabled={busy}
        onChange={event => select({ party: event.target.value, order: '', invoice: '' })} />}
      {(party || party === null) && <SelectField id="movement-order" label="سفارش مرتبط" value={orderId}
        options={choices.map(row => ({ value: row.id, label: [
          party === null && row.counterparty_name, row.number ?? row.id.slice(0, 8), formatDate(row.order_date),
        ].filter(Boolean).join(' · ') }))}
        placeholder="انتخاب سفارش" required disabled={busy || orders.loading || !choices.length}
        onChange={event => select({ ...selection, order: event.target.value, invoice: '' })} />}
      {orderId && documents.length > 0 && <div className="col-span-full">
        <SelectField id="movement-invoice" label="فاکتور مبنا" value={selection.invoice} disabled={busy}
          options={[{ value: '', label: 'ورود دستی از سفارش' }, ...documents.map(row => ({
            value: row.id, label: `${tradeDocumentReference(row)} · ${row.status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'}`,
          }))]} onChange={event => select({ ...selection, order: orderId, invoice: event.target.value })} />
      </div>}
    </div>
    {failed ? <ErrorState message={errorMessage(failed.error)} action={<Button onClick={failed.reload}>تلاش مجدد</Button>} />
      : loading ? <SkeletonRows rows={3} />
      : orders.data && !choices.length ? <EmptyState title="سفارشی برای ثبت گردش پیدا نشد." />
      : order.data && !lines.length ? <EmptyState title="این سفارش قلم انباری ندارد." />
      : orderId && !warehouses.data?.length ? <EmptyState title="انبار فعالی در دسترس نیست." />
      : ready && order.data && warehouses.data ? <DocumentForm key={orderId + ':' + selection.invoice}
        scope={scope} listPage={0} order={{ ...order.data, lines }} warehouses={warehouses.data}
        matchingAllowed={canViewOpposite} initialSource={source} embedded onBusy={onBusy} onEdited={setEdited} /> : null}
    <ConfirmDialog open={Boolean(pending)} title="تغییر سند مبنا" description="با تغییر سند، ردیف‌ها و ویرایش‌های این پیش‌نویس جایگزین می‌شوند."
      confirmLabel="تغییر سند" onCancel={() => setPending(undefined)}
      onConfirm={() => { if (pending) setSelection(pending); setEdited(false); setPending(undefined); }} />
  </>;
}
