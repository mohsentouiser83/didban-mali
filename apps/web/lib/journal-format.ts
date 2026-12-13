import type { DisplayUnit } from '@/lib/api/company';
import type { JournalKind, JournalLineInput } from '@/lib/api/journals';
import { toPersianDigits } from '@/lib/format';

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

function scaled(value: string, shift: number) {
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
  return pattern.test(normalized) && (scaled(normalized, 0)?.integer ?? 0n) > 0n;
}

export function journalTotals(lines: JournalLineInput[]) {
  const places = 12;
  let debit = 0n;
  let credit = 0n;
  for (const line of lines) {
    const amount = scaled(normalizeAmount(line.amount), line.unit === 'toman' ? 1 : 0);
    if (!amount || amount.integer <= 0n) continue;
    const rial = amount.integer * 10n ** BigInt(places - amount.places);
    if (line.side === 'debit') debit += rial;
    else credit += rial;
  }
  return { debit: decimalText(debit, places), credit: decimalText(credit, places), difference: decimalText(debit - credit, places) };
}

export function formatJournalAmount(rial: string, unit: DisplayUnit) {
  const amount = scaled(rial, unit === 'IRT' ? -1 : 0);
  if (!amount) return '—';
  const [whole, fraction] = decimalText(amount.integer, amount.places).split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, '٬');
  return toPersianDigits(grouped + (fraction ? `٫${fraction}` : ''));
}

const tehranDate = new Intl.DateTimeFormat('fa-IR-u-ca-persian-nu-latn', {
  year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'Asia/Tehran',
});
const plainDate = new Intl.DateTimeFormat('fa-IR-u-ca-persian-nu-latn', {
  year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'UTC',
});

function jalaliParts(date: Date, formatter: Intl.DateTimeFormat) {
  const parts = formatter.formatToParts(date);
  return ['year', 'month', 'day'].map((key) => parts.find(({ type }) => type === key)?.value ?? '');
}

export function journalDateInput(iso?: string) {
  const date = iso ? new Date(`${iso}T00:00:00Z`) : new Date();
  return toPersianDigits(jalaliParts(date, iso ? plainDate : tehranDate).join('/'));
}

export function journalDateToIso(value: string): string | null {
  const match = /^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$/.exec(latinDigits(value.trim()));
  if (!match) return null;
  const [, year, month, day] = match;
  const target = year + month.padStart(2, '0') + day.padStart(2, '0');
  const gregorianYear = Number(year) + 621;
  const millisecondsPerDay = 86_400_000;
  let low = Date.UTC(gregorianYear, 0, 1) / millisecondsPerDay;
  let high = Date.UTC(gregorianYear + 2, 0, 1) / millisecondsPerDay;
  while (low <= high) {
    const middle = Math.floor((low + high) / 2);
    const date = new Date(middle * millisecondsPerDay);
    const value = jalaliParts(date, plainDate).join('');
    if (value === target) return date.toISOString().slice(0, 10);
    if (value < target) low = middle + 1;
    else high = middle - 1;
  }
  return null;
}
