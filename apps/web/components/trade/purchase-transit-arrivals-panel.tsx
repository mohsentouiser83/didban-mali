'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { receiptPostingApi, type ReceiptPosting, type TradePostingScope, type TransitArrival } from '@/lib/api/trade-documents';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal, scaledTradeDecimal } from '@/lib/trade-orders';
import { JournalPostingReview } from './journal-posting-review';

export function PurchaseTransitArrivalsPanel({scope, posting}: {scope: TradePostingScope; posting: ReceiptPosting}) {
  const {can} = useCompany();
  const [adding, setAdding] = useState(false);
  const [selected, setSelected] = useState<TransitArrival | null>(null);
  const records = useResource(`purchase-transit:${scope.companyId}:${posting.receipt_id}`,
    signal => receiptPostingApi.arrivals(scope, posting.receipt_id, signal));
  const remaining = posting.lines.map(line => {
    const received = (records.data ?? []).filter(row => row.receipt_line_id === line.receipt_line_id && row.journal.status === 'posted')
      .reduce((sum, row) => sum + scaledTradeDecimal(row.quantity), 0n);
    const rest = scaledTradeDecimal(line.quantity) - received;
    const value = rest.toString().padStart(7, '0');
    return {line, rest, quantity: `${value.slice(0, -6)}.${value.slice(-6)}`};
  });
  function update(row: TransitArrival) {
    setAdding(false);
    setSelected(row);
    records.reload();
  }
  return <Panel className="space-y-3">
    <div className="flex flex-wrap justify-between gap-2">
      <PanelTitle>تحویل فیزیکی کالای در راه</PanelTitle>
      {can('inventory','create') && can('journals','create') && !!records.data && remaining.some(line => line.rest > 0) ? <Button id="purchase-transit-open" onClick={() => setAdding(true)}>ثبت تحویل فیزیکی</Button> : null}
    </div>
    {records.data ? <div className="space-y-1 text-sm">{remaining.map(row => <p key={row.line.receipt_line_id}>{row.line.item_name} · ماندهٔ تحویل {formatOrderQuantity(row.quantity)} {row.line.unit}</p>)}</div> : null}
    {records.loading ? <SkeletonRows/> : records.error ? <ErrorState message={errorMessage(records.error)} /> : <Table caption="سوابق تحویل کالای در راه" emptyContent={<EmptyState title="تحویل فیزیکی ثبت نشده است." />}><THead><tr><TH>کالا</TH><TH>مقدار</TH><TH>بها</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>
        {records.data?.length ? records.data.map(row => <TR key={row.journal.id}><TD>{posting.lines.find(line => line.receipt_line_id === row.receipt_line_id)?.item_name}</TD>
          <TD>{formatOrderQuantity(row.quantity)}</TD><TD>{formatOrderAmount(row.value_irr)}</TD>
          <TD>{row.journal.status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${posting.lines.find(line=>line.receipt_line_id===row.receipt_line_id)?.item_name??row.journal.id}`} triggerId={`purchase-transit-review-${row.journal.id}`} actions={[{ id: 'review', label: "بازبینی", onSelect: () => setSelected(row) }]}/></TD></TR>) : null}
      </tbody></Table>}
    <DialogPresence>{adding ? <ArrivalForm scope={scope} posting={posting} onClose={() => setAdding(false)} onSaved={update}/> : null}</DialogPresence>
    <DialogPresence>{selected ? <ArrivalReview key={selected.journal.id} scope={scope} posting={posting} row={selected} onClose={() => {setSelected(null); window.setTimeout(() => (document.getElementById(`purchase-transit-review-${selected.journal.id}`) ?? document.getElementById("purchase-transit-open"))?.focus(), 0);}} onSaved={update}/> : null}</DialogPresence>
  </Panel>;
}

function ArrivalForm({scope, posting, onClose, onSaved}: {scope: TradePostingScope; posting: ReceiptPosting; onClose: () => void; onSaved: (row: TransitArrival) => void}) {
  const [line, setLine] = useState(posting.lines[0]?.receipt_line_id ?? '');
  const [quantity, setQuantity] = useState('');
  const [date, setDate] = useState(journalDateInput);
  const [evidence, setEvidence] = useState('');
  const {busy, fieldErrors, formError, submit, reject} = useFormSubmit('purchase-arrival', {'lines.0.quantity':'quantity'});
  const requestKey = useTradeDraftRequestKey();
  async function save() {
    const iso = journalDateToIso(date), qty = parseOrderDecimal(quantity);
    if (!line) return reject({receipt_line_id: 'ردیف کالا را انتخاب کنید.'});
    if (!qty || qty === '0') return reject({quantity: 'مقدار تحویل‌شده را وارد کنید.'});
    if (!iso) return reject({document_date: 'تاریخ تحویل را بررسی کنید.'});
    if (!evidence.trim()) return reject({evidence: 'مدرک تحویل را وارد کنید.'});
    const values = {receipt_line_id: line, document_date: iso, quantity: qty, evidence: evidence.trim()};
    const row = await submit(() => receiptPostingApi.prepareArrival(scope, posting.receipt_id, {...values, arrival_id: requestKey(values)}));
    if (row) onSaved(row);
  }
  return <Dialog open placement="end" title="ثبت تحویل فیزیکی" onClose={() => {if (!busy) onClose();}} footer={<Button busy={busy} onClick={() => void save()}>آماده‌سازی سند</Button>}>
    <div className="space-y-3">
      <SelectField id="purchase-arrival-receipt_line_id" label="ردیف کالا" required value={line} options={posting.lines.map(row => ({value: row.receipt_line_id, label: `${row.item_name} · ${formatOrderQuantity(row.quantity)}`}))} onChange={event => setLine(event.target.value)} error={fieldErrors.receipt_line_id}/>
      <TextField id="purchase-arrival-quantity" label="مقدار تحویل‌شده" required ltr value={quantity} onChange={event => setQuantity(event.target.value)} error={fieldErrors['lines.0.quantity'] ?? fieldErrors.quantity}/>
      <TextField id="purchase-arrival-document_date" label="تاریخ تحویل (شمسی)" calendar required ltr value={date} onChange={event => setDate(event.target.value)} error={fieldErrors.document_date}/>
      <TextField id="purchase-arrival-evidence" label="مرجع مدرک تحویل" required maxLength={240} value={evidence} onChange={event => setEvidence(event.target.value)} error={fieldErrors.evidence}/>
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}

function ArrivalReview({scope, posting, row, onClose, onSaved}: {scope: TradePostingScope; posting: ReceiptPosting; row: TransitArrival; onClose: () => void; onSaved: (row: TransitArrival) => void}) {
  const {can} = useCompany();
  const {busy, formError, submit} = useFormSubmit('purchase-arrival-post');
  return <Dialog open placement="end" title="بازبینی سند تحویل فیزیکی" onClose={() => {if (!busy) onClose();}}>
    <div className="space-y-4">
      <p>{row.physical_evidence} · {formatOrderQuantity(row.quantity)} · {formatOrderAmount(row.value_irr)}</p>
      <JournalPostingReview journal={row.journal}/>
      {row.journal.status === 'draft' && can('inventory','approve') && can('journals','approve') && can('journals','post') ? <Button busy={busy} onClick={async () => {const result = await submit(() => receiptPostingApi.postArrival(scope, posting.receipt_id, row)); if (result) onSaved(result);}}>تأیید نسخه و ثبت قطعی تحویل</Button> : null}
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
