'use client';

import { useLayoutEffect, useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/dialog';
import { DocumentEntryLayout } from '@/components/ui/document-entry';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useOppositeTradeDocuments, useTradeDocumentWarehouses } from '@/hooks/use-trade-documents';
import { usePartyOrders, useTradeOrder } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import type { OrderKind } from '@/lib/api/trade-orders';
import { formatDate } from '@/lib/format';
import { availableMatchQuantity, tradeDocumentReference } from '@/lib/trade-documents';
import { tradeOrderPath } from '@/lib/trade-orders';
import { DocumentForm } from './document-editor-view';
import type { InvoiceLayout } from './invoice-entry';
import { ReferenceField } from './reference-field';

type Selection = { party: string; order: string; movement: string };

export function LinkedInvoice({ kind, layout, initialParty, busy, onBusy }: {
  kind: OrderKind;
  layout: InvoiceLayout;
  initialParty: string;
  busy: boolean;
  onBusy: (busy: boolean) => void;
}) {
  const { company: { company_id: id } } = useCompany();
  const [selection, setSelection] = useState<Selection>({ party: initialParty, order: '', movement: '' });
  const [pending, setPending] = useState<Selection>();
  const { party, movement } = selection;
  const purchase = kind === 'purchase';
  const prefix = 'linked-' + kind;
  const orders = usePartyOrders(kind, party);
  const choices = orders.data ?? [];
  const orderId = selection.order || (choices.length === 1 ? choices[0].id : '');
  const scope = { companyId: id, orderId, kind, documentType: 'invoice' as const };
  const movements = useOppositeTradeDocuments(scope, null, true);
  const documents = (movements.data ?? []).filter(row => row.status !== 'withdrawn'
    && row.lines.some(line => Boolean(availableMatchQuantity(line))));
  const source = documents.find(row => row.id === movement);
  const order = useTradeOrder(kind, source ? orderId : '');
  const warehouses = useTradeDocumentWarehouses(id, Boolean(source));
  const failure = [orders, movements, order, warehouses].find(resource => resource.error);
  const loading = orders.loading || movements.loading || order.loading || warehouses.loading;
  const ready = source && order.data && warehouses.data?.length && !failure && !loading;
  useLayoutEffect(() => {
    if (ready && document.activeElement === document.body) {
      document.getElementById(prefix + '-movement')?.focus({ preventScroll: true });
    }
  }, [prefix, ready]);

  function select(next: Selection) {
    if (busy) return;
    if (ready) setPending(next);
    else setSelection(next);
  }

  const fields = <Panel className="grid grid-cols-1 gap-3 sm:grid-cols-2">
    <ReferenceField id={prefix + '-party'} kind="counterparty" label={purchase ? 'تأمین‌کننده' : 'مشتری'}
      value={party} placeholder="انتخاب" required disabled={busy}
      onChange={event => select({ party: event.target.value, order: '', movement: '' })} />
    {choices.length > 1 && <SelectField id={prefix + '-order'} label="سفارش مرتبط" value={orderId}
      options={choices.map(row => ({ value: row.id, label: `${row.number ?? row.id.slice(0, 8)} · ${formatDate(row.order_date)}` }))}
      placeholder="انتخاب سفارش" required disabled={busy}
      onChange={event => select({ party, order: event.target.value, movement: '' })} />}
    {orderId && <div className={choices.length > 1 ? 'sm:col-span-2' : undefined}>
      <SelectField id={prefix + '-movement'} label={purchase ? 'رسید خرید' : 'حواله فروش'}
      value={movement} required placeholder="انتخاب" disabled={busy || movements.loading}
      options={documents.map(row => ({ value: row.id,
        label: `${tradeDocumentReference(row)} · ${row.status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'}` }))}
      onChange={event => select({ party, order: orderId, movement: event.target.value })} />
    </div>}
    {party && !loading && !failure && !choices.length && <p className="self-end text-sm text-muted">سفارشی برای این طرف حساب پیدا نشد.</p>}
    {orderId && !loading && !failure && !source && <div className="col-span-full flex flex-wrap items-center gap-3">
      {!documents.length && <p className="text-sm text-muted">سند دارای مقدار قابل‌تطبیق پیدا نشد.</p>}
      <ButtonLink variant="ghost" href={tradeOrderPath(id, kind) + '/' + orderId + '/documents/invoice/new'}>
        فاکتور از سفارش بدون گردش موجود
      </ButtonLink>
    </div>}
  </Panel>;

  const header = { ...layout, tabs: <>{layout.tabs}{fields}</> };
  return <>
    {ready && order.data && warehouses.data ? <DocumentForm key={source.id} scope={scope} listPage={0}
      order={{ ...order.data, lines: order.data.lines.filter(line => !line.asset_category_id) }}
      warehouses={warehouses.data} initialSource={source} matchingAllowed layout={header} onBusy={onBusy} />
      : <DocumentEntryLayout {...header}>
        {failure ? <ErrorState message={errorMessage(failure.error)} action={<Button onClick={failure.reload}>تلاش مجدد</Button>} />
          : loading ? <SkeletonRows rows={3} />
          : source && !warehouses.data?.length ? <ErrorState message="انبار فعالی در دسترس نیست." /> : null}
      </DocumentEntryLayout>}
    <ConfirmDialog open={Boolean(pending)} title="تغییر سند مبنا"
      description="با تغییر سند، ردیف‌ها و ویرایش‌های این فاکتور جایگزین می‌شوند."
      confirmLabel="تغییر سند" onCancel={() => setPending(undefined)}
      onConfirm={() => { if (pending) setSelection(pending); setPending(undefined); }} />
  </>;
}
