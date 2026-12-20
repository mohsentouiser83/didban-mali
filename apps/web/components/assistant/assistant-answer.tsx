'use client';
import { ChoiceField } from '@/components/ui/choice-field';

import { useState, type FormEvent } from 'react';
import { CreateSettlement } from '@/components/trade/settlement-workspace';
import { Button, ButtonLink } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { Dialog } from '@/components/ui/dialog';
import { SkeletonRows, ErrorState } from '@/components/ui/states';
import { useResource } from '@/hooks/use-resource';
import { useCompany } from '@/components/workspace/company-access-provider';
import { type AssistantRequest } from '@/lib/api/assistant';
import { tradeOrdersApi, type OrderKind } from '@/lib/api/trade-orders';
import { tradeDocumentsApi } from '@/lib/api/trade-documents';
import { masterApi } from '@/lib/api/master-data';
import { periodsApi } from '@/lib/api/periods';
import { journalDateToIso } from '@/lib/journal-format';
import { formatDate } from '@/lib/format';
import { errorMessage } from '@/lib/api/messages';
import { parseOrderDecimal } from '@/lib/trade-orders';

type AnswerProps = {
  request: AssistantRequest;
  onClose: () => void;
  onAnswer: (answer: Record<string, unknown>) => Promise<void>;
};
export function AssistantAnswer(props: AnswerProps) {
  if (props.request.required_field === 'settlement')
    return <CreateSettlement direction={props.request.context?.direction === 'payment' ? 'payment' : 'receipt'} onClose={props.onClose}
      submitDraft={(body) => props.onAnswer({ settlement: body })} />;
  return <ClarificationForm {...props} />;
}
function ClarificationForm({ request, onClose, onAnswer }: AnswerProps) {
  const { company } = useCompany();
  const id = company.company_id;
  const field = request.required_field ?? '';
  const kind = request.context?.kind === 'sale' ? 'sale' : 'purchase' satisfies OrderKind;
  const orderId = request.context?.order_id ?? '';
  const [value, setValue] = useState('');
  const [end, setEnd] = useState('');
  const [periodMode, setPeriodMode] = useState('year');
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [prices, setPrices] = useState<Record<string, string>>({});
  const [matches, setMatches] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const orders = useResource(field === 'order_id' ? `${id}:${kind}:orders` : null, async (signal) => {
    const rows = [];
    for (let offset = 0; ; offset += 100) {
      const page = await tradeOrdersApi.list(id, kind, 100, offset, signal);
      rows.push(...page);
      if (page.length < 100) return rows;
    }
  });
  const order = useResource(field === 'lines' && orderId ? orderId : null, (signal) => tradeOrdersApi.get(id, kind, orderId, signal));
  const movements = useResource(field === 'lines' && orderId ? `${orderId}:movements` : null, async (signal) => {
    const rows = [];
    for (let offset = 0; ; offset += 100) {
      const page = await tradeDocumentsApi.list({ companyId: id, orderId, kind, documentType: 'movement' }, 100, offset, signal, request.context?.warehouse_id);
      rows.push(...page);
      if (page.length < 100) return rows;
    }
  });
  const warehouses = useResource(field === 'warehouse_id' ? `${id}:warehouses` : null, (signal) => masterApi.list(id, 'warehouse', signal));
  const periods = useResource(field === 'period' ? `${id}:periods` : null, (signal) => periodsApi.list(id, signal));
  const loading = orders.loading || order.loading || movements.loading || warehouses.loading || periods.loading;
  const loadError = orders.error || order.error || movements.error || warehouses.error || periods.error;
  async function submit(event: FormEvent) {
    event.preventDefault();
    let answer: unknown = value;
    if (field === 'document_date' || field === 'as_of') answer = journalDateToIso(value);
    if (field === 'period') answer = periodMode === 'year' ? (value ? { fiscal_year: Number(value) } : null) :
      journalDateToIso(value) && journalDateToIso(end) ? { start_date: journalDateToIso(value), end_date: journalDateToIso(end) } : null;
    if (field === 'lines') {
      const selected = (order.data?.lines ?? []).filter((line) => quantities[line.id]?.trim());
      const lines = selected.map((line) => ({
        order_line_id: line.id, quantity: parseOrderDecimal(quantities[line.id]),
        unit_price_irr: prices[line.id] ? parseOrderDecimal(prices[line.id]) : null,
        matches: (movements.data ?? []).flatMap((doc) => doc.lines.filter((row) => row.order_line_id === line.id && matches[row.id]?.trim())
          .map((row) => ({ document_line_id: row.id, quantity: parseOrderDecimal(matches[row.id]) }))),
      }));
      answer = lines.length && lines.every((line) => line.quantity && line.matches.every((match) => match.quantity) && (!prices[line.order_line_id] || line.unit_price_irr)) ? lines : null;
    }
    if (!answer) { setError('مقدار معتبر را وارد کنید.'); return; }
    setBusy(true); setError('');
    try { await onAnswer({ [field]: answer }); }
    catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }
  return <Dialog open title="پاسخ به سؤال دستیار" description={request.question} onClose={() => { if (!busy) onClose(); }}
    footer={<><Button variant="secondary" disabled={busy} onClick={onClose}>بعداً</Button><Button type="submit" form="assistant-answer" busy={busy} disabled={loading || !!loadError}>ارسال پاسخ</Button></>}>
    <form id="assistant-answer" className="space-y-4" onSubmit={submit}>
      {loading ? <SkeletonRows rows={2} /> : loadError ? <ErrorState message={errorMessage(loadError)} /> :
        field === 'order_id' ? <>
          <SelectField id="assistant-order" label="سفارش" required placeholder="انتخاب سفارش" value={value} onChange={(e) => setValue(e.target.value)}
            options={(orders.data ?? []).map((row) => ({ value: row.id, label: `${row.counterparty_name} · ${formatDate(row.order_date)} · ${row.status === 'approved' ? 'تأیید‌شده' : 'پیش‌نویس'}` }))} />
          {!orders.data?.length && <div className="space-y-2"><p className="text-sm text-muted">سفارشی در دسترس نیست.</p><ButtonLink onClick={onClose} href={`/companies/${id}/${kind === 'purchase' ? 'purchases' : 'sales'}`}>باز کردن سفارش‌ها</ButtonLink></div>}
        </> :
        field === 'warehouse_id' ? <SelectField id="assistant-warehouse" label="انبار" required placeholder="انتخاب انبار" value={value} onChange={(e) => setValue(e.target.value)}
          options={(warehouses.data ?? []).filter((row) => row.is_active).map((row) => ({ value: row.id, label: row.name }))} /> :
        field === 'period' ? <>
          <ChoiceField label="نوع دوره" value={periodMode} options={[{value:"year",label:"سال مالی"},{value:"range",label:"بازه تاریخ"}]} onChange={value=>{setPeriodMode(value);setValue("");}}/>
          {periodMode === 'year' ? <SelectField id="assistant-period" label="سال مالی" required placeholder="انتخاب دوره" value={value} onChange={(e) => setValue(e.target.value)}
            options={(periods.data?.periods ?? []).map((row) => ({ value: String(row.fiscal_year), label: row.fiscal_year.toLocaleString('fa-IR', { useGrouping: false }) }))} /> : <>
            <TextField id="assistant-start" label="از تاریخ (شمسی)" calendar ltr required placeholder="۱۴۰۳/۰۱/۰۱" value={value} onChange={(e) => setValue(e.target.value)} />
            <TextField id="assistant-end" label="تا تاریخ (شمسی)" calendar ltr required value={end} onChange={(e) => setEnd(e.target.value)} />
          </>}
        </> : field === 'lines' ? (order.data?.lines ?? []).map((line) => <fieldset key={line.id} className="space-y-2 rounded-control border border-border p-3">
          <legend className="px-1 text-sm font-medium">{line.item_name} · ردیف {line.position.toLocaleString('fa-IR')} · {line.unit}</legend>
          <div className="grid gap-3 sm:grid-cols-2"><TextField id={`qty-${line.id}`} label="مقدار صورت‌حساب" inputMode="decimal" value={quantities[line.id] ?? ''} onChange={(e) => setQuantities((current) => ({ ...current, [line.id]: e.target.value }))} />
          <TextField id={`price-${line.id}`} label="بهای واحد (ریال)" placeholder={line.unit_price_irr} inputMode="decimal" value={prices[line.id] ?? ''} onChange={(e) => setPrices((current) => ({ ...current, [line.id]: e.target.value }))} /></div>
          {(movements.data ?? []).filter((doc) => doc.status !== 'withdrawn').flatMap((doc) => doc.lines.filter((row) => row.order_line_id === line.id).map((row) =>
            <TextField key={row.id} id={`match-${row.id}`} label={`مقدار تطبیق با گردش ${formatDate(doc.document_date)} · ${doc.warehouse_name} · ${doc.status === 'posted' ? 'ثبت‌شده' : 'پیش‌نویس'}`} inputMode="decimal" value={matches[row.id] ?? ''} onChange={(e) => setMatches((current) => ({ ...current, [row.id]: e.target.value }))} />))}
        </fieldset>) :
          <TextField id="assistant-value" label={field === 'source_id' ? 'شناسهٔ منبع' : 'تاریخ (شمسی)'} calendar={field !== 'source_id'} required ltr value={value} onChange={(e) => setValue(e.target.value)} />}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
    </form>
  </Dialog>;
}
