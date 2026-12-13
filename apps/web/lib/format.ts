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

// Jalali date and time in Tehran time with Persian digits.
export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? '—' : dateTime.format(date);
}
