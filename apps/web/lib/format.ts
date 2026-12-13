// Persian digits for display only. Raw values stay exact for calculation and requests.
const persianDigits = '۰۱۲۳۴۵۶۷۸۹';

export function toPersianDigits(value: string): string {
  return value.replace(/[0-9]/g, (digit) => persianDigits[Number(digit)]);
}
