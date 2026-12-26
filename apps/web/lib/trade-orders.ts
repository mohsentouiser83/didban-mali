import type { OrderKind, OrderLineInput } from '@/lib/api/trade-orders';
import { toPersianDigits } from '@/lib/format';
import { formatJournalAmount, latinDigits } from '@/lib/journal-format';

export const tradeOrderKind = {
  purchase: { path: 'purchases', module: 'purchasing', title: 'خرید', party: 'تأمین‌کننده' },
  sale: { path: 'sales', module: 'sales', title: 'فروش', party: 'مشتری' },
} as const;

export const orderPageSize = 25;

export function tradeOrderPath(companyId: string, kind: OrderKind) {
  return `/companies/${companyId}/${tradeOrderKind[kind].path}`;
}

export function readOrderListPage(value: string | string[] | undefined) {
  if (typeof value !== 'string' || !/^\d+$/.test(value)) return 0;
  const page = Number(value) - 1;
  return Number.isSafeInteger(page) && page >= 0 && Number.isSafeInteger(page * orderPageSize) ? page : 0;
}

export function withOrderListPage(path: string, page: number) {
  return page > 0 ? `${path}?page=${page + 1}` : path;
}

export function formatOrderAmount(value: string) {
  return `${formatJournalAmount(value, 'IRR')} ریال`;
}

export function formatOrderQuantity(value: string) {
  const [whole, fraction] = value.split('.');
  const trimmedFraction = fraction?.replace(/0+$/, '');
  return toPersianDigits(whole + (trimmedFraction ? `٫${trimmedFraction}` : ''));
}

export function parseOrderDecimal(value: string, originalCurrency = false): string | null {
  const normalized = latinDigits(value.trim())
    .replace(/٫/g, '.')
    .replace(/^\./, '0.')
    .replace(/^0+(?=\d)/, '');
  const pattern = originalCurrency ? /^(\d{1,20})(?:\.(\d{1,10}))?$/ : /^(\d{1,18})(?:\.(\d{1,6}))?$/;
  const match = pattern.exec(normalized);
  if (!match) return null;
  const fraction = match[2]?.replace(/0+$/, '');
  return match[1] + (fraction ? `.${fraction}` : '');
}

export function scaledTradeDecimal(value: string) {
  const [whole, fraction = ''] = value.split('.');
  return BigInt(whole + fraction.padEnd(6, '0'));
}

export function orderDraftSubtotal(lines: (Pick<OrderLineInput, 'quantity' | 'unit_price_irr'> & { unit_discount?: string })[]): string | null {
  let total = 0n;
  for (const line of lines) {
    const quantity = parseOrderDecimal(line.quantity);
    const price = parseOrderDecimal(line.unit_price_irr);
    const discount = parseOrderDecimal(line.unit_discount || '0');
    if (!quantity || quantity === '0' || price === null || discount === null) return null;
    const net = scaledTradeDecimal(price) - scaledTradeDecimal(discount);
    if (net < 0n) return null;
    total += scaledTradeDecimal(quantity) * net;
  }
  const digits = total.toString().padStart(13, '0');
  return `${digits.slice(0, -12)}.${digits.slice(-12)}`;
}

export function convertTradeQuantity(quantity: string, factor: string, scale=6): string|null {
  const entered=parseOrderDecimal(quantity), conversion=parseOrderDecimal(factor);
  if(!entered||entered==='0'||!conversion||conversion==='0')return null;
  const product=scaledTradeDecimal(entered)*scaledTradeDecimal(conversion);
  const resolution=10n**BigInt(12-scale);
  if(product%resolution!==0n)return null;
  const digits=product.toString().padStart(13,'0');
  return parseOrderDecimal(`${digits.slice(0,-12)}.${digits.slice(-12).replace(/0+$/,'')||'0'}`);
}
