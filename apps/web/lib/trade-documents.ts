import type { InvoiceCostInput } from './api/trade-documents';
import type { CostBasis } from './api/purchase-operations';
import type { FieldErrors } from '@/hooks/use-form-submit';
import { journalDateToIso } from './journal-format';
import type { OrderKind } from '@/lib/api/trade-orders';
import type { SaleInvoiceBillingTiming, TradeDocument, TradeDocumentLine, TradeDocumentScope, TradeDocumentType } from '@/lib/api/trade-documents';
import { formatDate, toPersianDigits } from '@/lib/format';
import { scaledTradeDecimal, tradeOrderPath } from '@/lib/trade-orders';

export const tradeDocumentTypes = ['movement', 'invoice'] as const;
export const tradeDocumentPageSize = 10;
export const tradeDocumentLimits = { lines: 100, matchesPerLine: 100, matchesPerDocument: 1000 } as const;

export const saleInvoiceBillingTimingLabels: Record<SaleInvoiceBillingTiming, string> = {
  after_delivery: 'پس از تحویل',
  before_delivery: 'پیش از تحویل',
};

export function isSaleInvoiceBillingTiming(value: string): value is SaleInvoiceBillingTiming {
  return value === 'after_delivery' || value === 'before_delivery';
}

export function isTradeDocumentType(value: string): value is TradeDocumentType {
  return value === 'movement' || value === 'invoice';
}

export function oppositeDocumentType(documentType: TradeDocumentType): TradeDocumentType {
  return documentType === 'invoice' ? 'movement' : 'invoice';
}

export function tradeDocumentLabel(kind: OrderKind, documentType: TradeDocumentType) {
  if (documentType === 'invoice') return kind === 'purchase' ? 'فاکتور خرید' : 'فاکتور فروش';
  return kind === 'purchase' ? 'رسید انبار' : 'حوالهٔ انبار';
}

export function tradeDocumentPath({ companyId, kind, orderId, documentType }: TradeDocumentScope) {
  return `${tradeOrderPath(companyId, kind)}/${orderId}/documents/${documentType}`;
}

export function tradeDocumentReference(document: TradeDocument) {
  return `${formatDate(document.document_date)} · ${document.warehouse_name} · ${document.id.slice(0, 8)}`;
}

export function tradeDocumentLineLabel(document: TradeDocument, line: TradeDocumentLine) {
  return `${tradeDocumentReference(document)} · ردیف ${toPersianDigits(String(line.position))}`;
}

export function availableMatchQuantity(line: TradeDocumentLine) {
  if (line.asset_category_id) return null;
  if(line.available_match_quantity!==undefined&&line.available_match_quantity!==null)return scaledTradeDecimal(line.available_match_quantity)>0n?line.available_match_quantity:null;
  const linked = line.matches.reduce((sum, match) => sum + scaledTradeDecimal(match.quantity), 0n);
  const available = scaledTradeDecimal(line.quantity) - linked;
  const digits = available.toString().padStart(7, '0');
  return available > 0n ? `${digits.slice(0, -6)}.${digits.slice(-6)}` : null;
}

export type MatchReference = { document: TradeDocument; line: TradeDocumentLine };

export function matchReferences(documents: TradeDocument[]) {
  return documents.filter(document=>document.status!=='withdrawn').flatMap((document) =>
    document.lines.filter(line => !line.asset_category_id).map((line) => ({ document, line })));
}

// An omitted party follows the invoice supplier. An empty string is an explicit choice.
export type InvoiceCostDraft = {key:string;date:string;party?:string;basis:CostBasis;amount:string;reference:string};

export function invoiceCosts(rows:InvoiceCostDraft[],errors:FieldErrors,supplierId:string):InvoiceCostInput[] {
  return rows.map((row,index)=>{
    const date=journalDateToIso(row.date);
    const path=`costs.${index}`;
    if(!date) errors[`${path}.cost_date`]='تاریخ معتبر وارد کنید.';
    if(!/^\d{1,24}$/.test(row.amount)||BigInt(row.amount)===0n) errors[`${path}.amount_irr`]='مبلغ مثبت ریالی وارد کنید.';
    if(!row.reference.trim()) errors[`${path}.reference`]='مرجع هزینه را وارد کنید.';
    return {cost_date:date??'',counterparty_id:(row.party??supplierId)||null,basis:row.basis,amount_irr:row.amount,reference:row.reference.trim()};
  });
}
