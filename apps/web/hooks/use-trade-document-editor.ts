'use client';

import { useRouter } from 'next/navigation';
import { useRef, useState, type FormEvent } from 'react';

import { useToast } from '@/components/ui/toast';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { tradeDocumentsApi, type TradeDocumentInput, type TradeDocumentMatch, type TradeDocumentScope } from '@/lib/api/trade-documents';
import type { Order } from '@/lib/api/trade-orders';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { availableMatchQuantity, tradeDocumentLabel, tradeDocumentPath, type MatchReference } from '@/lib/trade-documents';
import { orderDraftSubtotal, parseOrderDecimal, scaledTradeDecimal, withOrderListPage } from '@/lib/trade-orders';

type DraftMatch = TradeDocumentMatch & { key: number };
type DraftLine = {
  key: number;
  order_line_id: string;
  quantity: string;
  unit_price_irr: string;
  matches: DraftMatch[];
};

const emptyLine = (key: number): DraftLine => ({
  key, order_line_id: '', quantity: '', unit_price_irr: '', matches: [],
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
  if (invoice && price === null) errors[`${field}.unit_price_irr`] = 'قیمت معتبر با حداکثر ۱۸ رقم صحیح و ۶ رقم اعشار وارد کنید.';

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
        errors[`${matchField}.quantity`] = 'مقدار واردشده از مقدار قابل‌تطبیق ردیف بیشتر است.';
      }
      if (quantity && matched > scaledTradeDecimal(quantity)) {
        errors[`${matchField}.quantity`] = 'جمع تطبیق از مقدار ردیف بیشتر است.';
      }
    }
    return { document_line_id: match.document_line_id, quantity: matchQuantity ?? '' };
  });

  return { order_line_id: line.order_line_id, quantity: quantity ?? '', unit_price_irr: price, matches };
}

export function useTradeDocumentEditor(scope: TradeDocumentScope, order: Order, listPage: number) {
  const invoice = scope.documentType === 'invoice';
  const router = useRouter();
  const toast = useToast();
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('trade-document');
  const [date, setDate] = useState(journalDateInput);
  const [warehouse, setWarehouse] = useState('');
  const [lines, setLines] = useState(() => [emptyLine(0)]);
  const nextKey = useRef(1);
  const requestKey = useTradeDraftRequestKey();

  function chooseWarehouse(value: string) {
    setWarehouse(value);
    clearErrors();
    setLines((current) => current.map((line) => ({ ...line, matches: [] })));
  }

  function updateLine(index: number, update: (line: DraftLine) => DraftLine) {
    setLines((current) => current.map((line, position) => position === index ? update(line) : line));
  }

  function chooseOrderLine(index: number, id: string) {
    const price = order.lines.find((line) => line.id === id)?.unit_price_irr ?? '';
    clearErrors();
    updateLine(index, (line) => ({ ...line, order_line_id: id, quantity: '', unit_price_irr: invoice ? price : '', matches: [] }));
  }

  function addLine() {
    const key = nextKey.current++;
    setLines((current) => [...current, emptyLine(key)]);
    window.setTimeout(() => document.getElementById(`trade-document-lines.${lines.length}.order_line_id`)?.focus(), 0);
  }

  function removeLine(index: number) {
    clearErrors();
    const adjacent = index + 1 < lines.length ? index + 1 : index - 1;
    document.getElementById(`trade-document-lines.${adjacent}.order_line_id`)?.focus();
    setLines((current) => current.filter((_, position) => position !== index));
  }

  function addMatch(index: number) {
    const key = nextKey.current++;
    const nextIndex = lines[index].matches.length;
    updateLine(index, (line) => ({ ...line, matches: [...line.matches, { key, document_line_id: '', quantity: '' }] }));
    window.setTimeout(() => document.getElementById(`trade-document-lines.${index}.matches.${nextIndex}.document_line_id`)?.focus(), 0);
  }

  function updateMatch(index: number, matchIndex: number, field: keyof TradeDocumentMatch, value: string) {
    updateLine(index, (line) => ({ ...line, matches: line.matches.map((match, position) => position === matchIndex ? {
      ...match, [field]: value,
    } : match) }));
  }

  function removeMatch(index: number, matchIndex: number) {
    clearErrors();
    document.getElementById(`trade-document-lines.${index}.order_line_id`)?.focus();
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
    const normalized = lines.map((line, index) => lineValues(line, index, order, invoice, references, errors));
    if (!documentDate || Object.keys(errors).length) {
      reject(errors);
      return;
    }
    const body: TradeDocumentInput = { document_date: documentDate, warehouse_id: warehouse, lines: normalized };
    const saved = await submit(() => tradeDocumentsApi.create(scope, body, requestKey(body)));
    if (saved) {
      toast.success(`پیش‌نویس ${tradeDocumentLabel(scope.kind, scope.documentType)} ذخیره شد.`);
      router.push(withOrderListPage(`${tradeDocumentPath(scope)}/${saved.id}`, listPage));
    }
  }

  return {
    date, setDate, warehouse, chooseWarehouse, lines, updateLine, chooseOrderLine, addLine, removeLine,
    addMatch, updateMatch, removeMatch, onSubmit, busy, fieldErrors, formError,
    subtotal: invoice ? orderDraftSubtotal(lines) : null,
    matchCount: lines.reduce((count, line) => count + line.matches.length, 0),
  };
}
