import type { DisplayUnit } from '@/lib/api/company';
import type { JournalKind, JournalLineInput } from '@/lib/api/journals';
import { toPersianDigits } from '@/lib/format';
import { isoToJalali, jalaliToIso } from '@/lib/jalali';

export const kindLabel: Record<JournalKind, string> = {
  manual: 'عادی',
  opening: 'افتتاحیه',
  closing: 'اختتامیه',
  template: 'از الگو',
  reversal: 'برگشتی',
  replacement: 'جایگزین',
};

export const unitLabel: Record<DisplayUnit, string> = { IRR: 'ریال', IRT: 'تومان' };

export function latinDigits(value: string) {
  return value
    .replace(/[۰-۹]/g, (digit) => String(digit.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (digit) => String(digit.charCodeAt(0) - 0x0660));
}

export function normalizeAmount(value: string) {
  return latinDigits(value).trim().replace(/[٬,  ]/g, '').replace(/٫/g, '.');
}

const decimal = /^([+-]?)(\d{1,40})(?:\.(\d{1,12}))?$/;

export function scaledAmount(value: string, shift = 0) {
  const match = decimal.exec(value);
  if (!match) return null;
  const fraction = match[3] ?? '';
  const sign = match[1] === '-' ? -1n : 1n;
  return { integer: BigInt(match[2] + fraction) * sign, places: fraction.length - shift };
}

function decimalText(integer: bigint, places: number) {
  const sign = integer < 0n ? '-' : '';
  const digits = (integer < 0n ? -integer : integer).toString();
  if (places <= 0) return sign + digits + '0'.repeat(-places);
  const padded = digits.padStart(places + 1, '0');
  const fraction = padded.slice(-places).replace(/0+$/, '');
  return sign + padded.slice(0, -places) + (fraction ? `.${fraction}` : '');
}

// D29: whole rials only; a toman amount may carry one decimal place (one rial).
export function journalAmountIsValid(value: string, unit: JournalLineInput['unit']) {
  const normalized = normalizeAmount(value);
  const pattern = unit === 'toman' ? /^\d{1,24}(?:\.\d)?$/ : /^\d{1,24}$/;
  return pattern.test(normalized) && (scaledAmount(normalized)?.integer ?? 0n) > 0n;
}

export function journalTotals(lines: JournalLineInput[]) {
  const places = 12;
  let debit = 0n;
  let credit = 0n;
  for (const line of lines) {
    const amount = scaledAmount(normalizeAmount(line.amount), line.unit === 'toman' ? 1 : 0);
    if (!amount || amount.integer <= 0n) continue;
    const rial = amount.integer * 10n ** BigInt(places - amount.places);
    if (line.side === 'debit') debit += rial;
    else credit += rial;
  }
  return { debit: decimalText(debit, places), credit: decimalText(credit, places), difference: decimalText(debit - credit, places) };
}

export function sumRialAmounts(values: string[]) {
  const places = 12;
  let total = 0n;
  for (const value of values) {
    const amount = scaledAmount(value);
    if (!amount) return null;
    total += amount.integer * 10n ** BigInt(places - amount.places);
  }
  return decimalText(total, places);
}

export function formatJournalAmount(rial: string, unit: DisplayUnit) {
  const amount = scaledAmount(rial, unit === 'IRT' ? -1 : 0);
  return amount ? formatScaledAmount(amount.integer, amount.places) : '—';
}

export function formatScaledAmount(integer: bigint, places: number) {
  const [whole, fraction] = decimalText(integer, places).split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, '٬');
  return toPersianDigits(grouped + (fraction ? `٫${fraction}` : ''));
}

// Today's Gregorian date in Tehran. Intl supplies only the time zone; the
// calendar conversion is the arithmetic in lib/jalali, matching the backend.
const tehranToday = new Intl.DateTimeFormat('en-CA', {
  year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'Asia/Tehran',
});

export function tehranIsoToday() {
  const parts = tehranToday.formatToParts(new Date());
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((entry) => entry.type === type)?.value ?? '';
  return `${part('year')}-${part('month')}-${part('day')}`;
}

export function journalDateInput(iso?: string) {
  const date = isoToJalali(iso ?? tehranIsoToday());
  if (!date) return '';
  const pad = (value: number) => String(value).padStart(2, '0');
  return toPersianDigits(`${date.year}/${pad(date.month)}/${pad(date.day)}`);
}

export function journalDateToIso(value: string): string | null {
  const match = /^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$/.exec(latinDigits(value.trim()));
  if (!match) return null;
  const [year, month, day] = match.slice(1).map(Number);
  return jalaliToIso({ year, month, day });
}
