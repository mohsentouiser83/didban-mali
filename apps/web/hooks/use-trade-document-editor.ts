'use client';

import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useRef, useState, type FormEvent } from 'react';

import { useToast } from '@/components/ui/toast';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { tradeDocumentsApi, type TradeDocument, type TradeDocumentInput, type TradeDocumentMatch, type TradeDocumentScope } from '@/lib/api/trade-documents';
import type { Order } from '@/lib/api/trade-orders';
import type { FxRate } from '@/lib/api/fx-rates';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { availableMatchQuantity, invoiceCosts, tradeDocumentLabel, tradeDocumentPath, type InvoiceCostDraft, type MatchReference } from '@/lib/trade-documents';
import { orderDraftSubtotal, parseOrderDecimal, scaledTradeDecimal, withOrderListPage } from '@/lib/trade-orders';

type DraftMatch = TradeDocumentMatch & { key: number };
type DraftLine = {
  key: number;
  order_line_id: string;
  quantity: string;
  lot_id: string;
  unit_price_irr: string;
  matches: DraftMatch[];
};

const emptyLine = (key: number): DraftLine => ({
  key, order_line_id: '', quantity: '', lot_id: '', unit_price_irr: '', matches: [],
});

function exactPositive(value: string) {
  const parsed = parseOrderDecimal(value);
  return parsed === '0' ? null : parsed;
}

function lineValues(
  line: DraftLine,
  index: number,
  order: Order,
  invoice: boolean,
  foreign: boolean,
  references: ReadonlyMap<string, MatchReference>,
  errors: FieldErrors,
) {
  const field = `lines.${index}`;
  const original = order.lines.find(({ id }) => id === line.order_line_id);
  const quantity = exactPositive(line.quantity);
  const price = invoice ? parseOrderDecimal(line.unit_price_irr) : null;

  if (!original) errors[`${field}.order_line_id`] = 'ردیف سفارش را انتخاب کنید.';
  if (!quantity) errors[`${field}.quantity`] = 'مقدار مثبت با حداکثر ۱۸ رقم صحیح و ۶ رقم اعشار وارد کنید.';
  else if (original && scaledTradeDecimal(quantity) > scaledTradeDecimal(original.quantity)) {
    errors[`${field}.quantity`] = 'مقدار این ردیف از مقدار سفارش بیشتر است.';
  }
  if (invoice && (price === null || (foreign && price === '0'))) errors[`${field}.unit_price_irr`] = 'قیمت معتبر با حداکثر ۱۸ رقم صحیح و ۶ رقم اعشار وارد کنید.';

  let matched = 0n;
  const matches = line.matches.map((match, matchIndex) => {
    const matchField = `${field}.matches.${matchIndex}`;
    const reference = references.get(match.document_line_id);
    const matchQuantity = exactPositive(match.quantity);
    const available = reference ? availableMatchQuantity(reference.line) : null;
    if (!reference || reference.line.order_line_id !== line.order_line_id) {
      errors[`${matchField}.document_line_id`] = 'ردیف سند مرتبط را انتخاب کنید.';
    }
    if (!matchQuantity) errors[`${matchField}.quantity`] = 'مقدار مثبت با حداکثر ۶ رقم اعشار وارد کنید.';
    else {
      const scaled = scaledTradeDecimal(matchQuantity);
      matched += scaled;
      if (reference && (!available || scaled > scaledTradeDecimal(available))) {
        errors[`${matchField}.quantity`] = 'مقدار وارد‌شده از مقدار قابل‌تطبیق ردیف بیشتر است.';
      }
      if (quantity && matched > scaledTradeDecimal(quantity)) {
        errors[`${matchField}.quantity`] = 'جمع تطبیق از مقدار ردیف بیشتر است.';
      }
    }
    return { document_line_id: match.document_line_id, quantity: matchQuantity ?? '' };
  });

  return { order_line_id: line.order_line_id, quantity: quantity ?? '', unit_price_irr: foreign ? null : price, ...(foreign ? {unit_price_currency:price} : {}), lot_id: invoice ? null : line.lot_id || null, matches };
}

function initialLines(order:Order, source:TradeDocument|null|undefined, invoice:boolean):DraftLine[] {
  if(!source)return [emptyLine(0)];
  const rows=new Map<string,DraftLine>();
  let key=0;
  for(const entry of source.lines){
    const quantity=availableMatchQuantity(entry);
    if(!quantity)continue;
    const existing=rows.get(entry.order_line_id);
    const match={key:key++,document_line_id:entry.id,quantity};
    if(existing){
      const combined=scaledTradeDecimal(existing.quantity)+scaledTradeDecimal(quantity);
      const digits=combined.toString().padStart(7,'0');
      existing.quantity=`${digits.slice(0,-6)}.${digits.slice(-6)}`;
      existing.matches.push(match);
    }else{
      rows.set(entry.order_line_id,{...emptyLine(key++),order_line_id:entry.order_line_id,quantity,
        unit_price_irr:invoice?(order.lines.find(line=>line.id===entry.order_line_id)?.unit_price_irr??''):'',
        matches:[match]});
    }
  }
  return rows.size?[...rows.values()]:[emptyLine(0)];
}

export function useTradeDocumentEditor(scope: TradeDocumentScope, order: Order, listPage: number, initialSource?:TradeDocument|null, prefix = 'trade-document') {
  const invoice = scope.documentType === 'invoice';
  const router = useRouter();
  const toast = useToast();
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit(prefix);
  const [date, setDateValue] = useState(journalDateInput);
  const [currency,setCurrencyValue]=useState('');
  const [rate,setRate]=useState<FxRate|null>(null);
  function setDate(value:string){setDateValue(value);setRate(null);}
  function setCurrency(value:string){setCurrencyValue(value);setRate(null);setLines(current=>current.map(line=>({...line,unit_price_irr:''})));}
  const [warehouse, setWarehouse] = useState(initialSource?.warehouse_id??'');
  const [lines, setLines] = useState(() => initialLines(order,initialSource,invoice));
  const [initial] = useState(() => ({ date, warehouse, lines }));
  const [costs,setCosts]=useState<InvoiceCostDraft[]>([]);
  const nextKey = useRef(lines.length+lines.reduce((count,row)=>count+row.matches.length,0)+1);
  const requestKey = useTradeDraftRequestKey();

  function chooseWarehouse(value: string) {
    setWarehouse(value);
    clearErrors();
    setLines((current) => current.map((line) => ({ ...line, lot_id: '', matches: [] })));
  }

  function updateLine(index: number, update: (line: DraftLine) => DraftLine) {
    setLines((current) => current.map((line, position) => position === index ? update(line) : line));
  }

  function chooseOrderLine(index: number, id: string) {
    const price = currency ? '' : order.lines.find((line) => line.id === id)?.unit_price_irr ?? '';
    clearErrors();
    updateLine(index, (line) => ({ ...line, order_line_id: id, quantity: '', lot_id: '', unit_price_irr: invoice ? price : '', matches: [] }));
  }

  function addLine() {
    const key = nextKey.current++;
    setLines((current) => [...current, emptyLine(key)]);
    window.setTimeout(() => document.getElementById(`${prefix}-lines.${lines.length}.order_line_id`)?.focus(), 0);
  }

  function removeLine(index: number) {
    clearErrors();
    const adjacent = index + 1 < lines.length ? index + 1 : index - 1;
    document.getElementById(`${prefix}-lines.${adjacent}.order_line_id`)?.focus();
    setLines((current) => current.filter((_, position) => position !== index));
  }

  function addMatch(index: number) {
    const key = nextKey.current++;
    const nextIndex = lines[index].matches.length;
    updateLine(index, (line) => ({ ...line, matches: [...line.matches, { key, document_line_id: '', quantity: '' }] }));
    window.setTimeout(() => document.getElementById(`${prefix}-lines.${index}.matches.${nextIndex}.document_line_id`)?.focus(), 0);
  }

  function updateMatch(index: number, matchIndex: number, field: keyof TradeDocumentMatch, value: string) {
    updateLine(index, (line) => ({ ...line, matches: line.matches.map((match, position) => position === matchIndex ? {
      ...match, [field]: value,
    } : match) }));
  }

  function removeMatch(index: number, matchIndex: number) {
    clearErrors();
    document.getElementById(`${prefix}-lines.${index}.order_line_id`)?.focus();
    updateLine(index, (line) => ({ ...line, matches: line.matches.filter((_, position) => position !== matchIndex) }));
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>, matches: MatchReference[]) {
    event.preventDefault();
    if (busy) return;
    const errors: FieldErrors = {};
    const documentDate = journalDateToIso(date);
    if (!documentDate) errors.document_date = 'تاریخ شمسی سند را وارد کنید.';
    if (!warehouse) errors.warehouse_id = 'انبار را انتخاب کنید.';
    const references = new Map(matches.map((reference) => [reference.line.id, reference]));
    const normalized = lines.map((line, index) => lineValues(line, index, order, invoice, Boolean(currency), references, errors));
    const normalizedCosts=invoiceCosts(costs,errors,order.counterparty_id);
    if(currency&&(!rate||rate.currency_code!==currency))errors.rate_version='نسخه نرخ را انتخاب کنید.';
    if (!documentDate || Object.keys(errors).length) {
      reject(errors);
      return;
    }
    const body: TradeDocumentInput = { document_date: documentDate, warehouse_id: warehouse, lines: normalized, ...(normalizedCosts.length?{costs:normalizedCosts}:{}), ...(currency&&rate?{currency_code:currency,rate_effective_date:rate.effective_date,rate_version:rate.version,rate_irr:rate.rate_irr,rate_source:rate.source}:{}) };
    const saved = await submit(() => tradeDocumentsApi.create(scope, body, requestKey(body)));
    if (saved) {
      toast.success(`پیش‌نویس ${tradeDocumentLabel(scope.kind, scope.documentType)} ذخیره شد.`);
      const target=withOrderListPage(`${tradeDocumentPath(scope)}/${saved.id}`, listPage);
      router.push(!invoice&&initialSource?`${target}${target.includes("?")?"&":"?"}source_invoice_id=${initialSource.id}`:target);
    }
  }

  return {
    edited: initial.lines !== lines || initial.date !== date || initial.warehouse !== warehouse,
    prefix, date, setDate, currency,setCurrency,rate,setRate,costs,setCosts,warehouse, chooseWarehouse, lines, updateLine, chooseOrderLine, addLine, removeLine,
    addMatch, updateMatch, removeMatch, onSubmit, busy, fieldErrors, formError,
    subtotal: invoice && lines.every(line => line.order_line_id && (!currency || parseOrderDecimal(line.unit_price_irr) !== '0'))
      ? orderDraftSubtotal(lines) : null,
    matchCount: lines.reduce((count, line) => count + line.matches.length, 0),
  };
}
