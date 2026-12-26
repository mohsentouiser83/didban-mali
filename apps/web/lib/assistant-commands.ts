import { latinDigits, normalizeAmount } from './journal-format';
import { normalizeNavigationSearch } from './settings-catalog';
import { parseOrderDecimal, scaledTradeDecimal } from './trade-orders';

export type WorkKind = 'sale' | 'purchase' | 'receipt' | 'payment';
export const workLabels: Record<WorkKind, string> = {
  sale: 'فاکتور فروش', purchase: 'فاکتور خرید', receipt: 'ثبت دریافت', payment: 'ثبت پرداخت',
};

export function cleanCommand(text: string) {
  return latinDigits(text).replace(/ي/g, 'ی').replace(/ك/g, 'ک').replace(/‌/g, ' ')
    .replace(/[؟?!]+$/g, '').trim().replace(/\s+/g, ' ').replace(/^لطفاً? /, '');
}

export function workCommand(text: string): WorkKind | undefined {
  const match = /^(?:ثبت |ایجاد |صدور )?(فاکتور فروش|فاکتور خرید|دریافت|پرداخت)(?: جدید| ثبت کن| بزن| باز کن)?$/.exec(text);
  if (!match) return;
  return ({ 'فاکتور فروش': 'sale', 'فاکتور خرید': 'purchase', دریافت: 'receipt', پرداخت: 'payment' } as const)[
    match[1] as 'فاکتور فروش' | 'فاکتور خرید' | 'دریافت' | 'پرداخت'
  ];
}

export function parseCopyRequest(command: string) {
  const match = /^برای (.+?) مثل (?:دفعه|بار|خرید) (?:قبل|قبلی)(?:.*)$/.exec(command);
  if (!match) return;
  return { name: match[1].replace(/^آقای |^خانم /, ''), double: /دو برابر|2 برابر/.test(command) };
}

export function matchingReferences<T extends { name: string; code: string }>(rows: T[], query: string) {
  const term = normalizeNavigationSearch(query);
  const exact = rows.filter(row => [row.name, row.code].some(value => normalizeNavigationSearch(value) === term));
  return exact.length ? exact : rows.filter(row => normalizeNavigationSearch(row.name).includes(term));
}

export function commandAmount(raw: string, unit = '') {
  const value = parseOrderDecimal(normalizeAmount(raw), true);
  if (!value) return null;
  if (unit !== 'تومان') return value;
  const [whole, fraction = ''] = value.split('.');
  if (fraction.length > 1) return null;
  return (BigInt(whole) * 10n + BigInt(fraction || '0')).toString();
}

export function doubleQuantity(raw: string) {
  const value = parseOrderDecimal(raw);
  if (!value || value === '0') return null;
  const doubled = scaledTradeDecimal(value) * 2n;
  return parseOrderDecimal(`${doubled / 1000000n}.${String(doubled % 1000000n).padStart(6, '0')}`);
}

export function rowNumber(raw: string) {
  const words = ['اول', 'دوم', 'سوم', 'چهارم', 'پنجم'];
  return words.includes(raw) ? words.indexOf(raw) + 1 : Number(raw);
}
