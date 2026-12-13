// Persian digits for display only. Raw values stay exact for calculation and requests.
const persianDigits = '۰۱۲۳۴۵۶۷۸۹';

export function toPersianDigits(value: string): string {
  return value.replace(/[0-9]/g, (digit) => persianDigits[Number(digit)]);
}

const dateTime = new Intl.DateTimeFormat('fa-IR-u-ca-persian', {
  year: 'numeric',
  month: 'long',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Asia/Tehran',
});

const plainDate = new Intl.DateTimeFormat('fa-IR-u-ca-persian', {
  year: 'numeric',
  month: 'long',
  day: 'numeric',
  timeZone: 'UTC',
});

// A financial date (YYYY-MM-DD, no time) in Jalali with Persian digits.
// Formatting in UTC keeps the calendar day unchanged.
export function formatDate(isoDate: string): string {
  const date = new Date(`${isoDate}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? '—' : plainDate.format(date);
}

const monthOnly = new Intl.DateTimeFormat('fa-IR-u-ca-persian', { month: 'long', timeZone: 'UTC' });

// The Jalali month name of a financial date (YYYY-MM-DD).
export function formatMonthName(isoDate: string): string {
  const date = new Date(`${isoDate}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? '—' : monthOnly.format(date);
}

// Jalali date and time in Tehran time with Persian digits.
export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? '—' : dateTime.format(date);
}
