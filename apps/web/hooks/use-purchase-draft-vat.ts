'use client';

import { useEffect, useState } from 'react';
import { previewDirectPurchaseVat, type PurchaseVatDraft } from '@/lib/api/trade-documents';
import { journalDateToIso } from '@/lib/journal-format';
import { parseOrderDecimal, scaledTradeDecimal } from '@/lib/trade-orders';
import { useResource } from './use-resource';

export type PurchaseVatLine = { itemId: string; quantity: string; price: string; discount: string };

function previewRequest(date: string, lines: PurchaseVatLine[]): PurchaseVatDraft | null {
  const day = journalDateToIso(date);
  if (!day) return null;
  const entries = [];
  for (const line of lines) {
    const quantity = parseOrderDecimal(line.quantity);
    const price = parseOrderDecimal(line.price);
    const discount = parseOrderDecimal(line.discount || '0');
    if (!line.itemId || !quantity || quantity === '0' || price === null || discount === null
      || scaledTradeDecimal(discount) > scaledTradeDecimal(price)) return null;
    entries.push({ item_id: line.itemId, quantity, unit_price_irr: price, unit_discount: discount });
  }
  return { document_date: day, lines: entries };
}

export function usePurchaseDraftVat(companyId: string, date: string, lines: PurchaseVatLine[], enabled: boolean) {
  const body = enabled ? previewRequest(date, lines) : null;
  const key = body ? `purchase-draft-vat:${companyId}:${JSON.stringify(body)}` : null;
  const [settledKey, setSettledKey] = useState<string | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setSettledKey(key), 300);
    return () => clearTimeout(timer);
  }, [key]);
  const result = useResource(key === settledKey ? key : null, signal => previewDirectPurchaseVat(companyId, body!, signal));
  return { ...result, loading: result.loading || Boolean(key && key !== settledKey) };
}
