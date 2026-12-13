// Jalali (Solar Hijri) calendar arithmetic for financial dates.
// Mirrors apps/api/didban/company/jalali.py: Borkowski's leap-year breaks, as in
// jalaali-js, which agree with the official Iranian calendar for 1178 to 1633.
// Financial dates are plain dates, so nothing here depends on time zones or ICU.

export const JALALI_MIN_YEAR = 1178;
export const JALALI_MAX_YEAR = 1633;

export type JalaliDate = { year: number; month: number; day: number };

const BREAKS = [-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210, 1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178];

const div = (a: number, b: number) => Math.trunc(a / b);
const mod = (a: number, b: number) => a - Math.trunc(a / b) * b;

// Leap offset, the Gregorian year it starts in, and the March day of Farvardin 1.
function calendar(year: number) {
  const gregorianYear = year + 621;
  let leapJalali = -14;
  let previous = BREAKS[0];
  let jump = 0;
  for (let index = 1; index < BREAKS.length; index += 1) {
    const next = BREAKS[index];
    jump = next - previous;
    if (year < next) break;
    leapJalali += div(jump, 33) * 8 + div(mod(jump, 33), 4);
    previous = next;
  }
  let elapsed = year - previous;
  leapJalali += div(elapsed, 33) * 8 + div(mod(elapsed, 33) + 3, 4);
  if (mod(jump, 33) === 4 && jump - elapsed === 4) leapJalali += 1;
  const leapGregorian = div(gregorianYear, 4) - div((div(gregorianYear, 100) + 1) * 3, 4) - 150;
  const march = 20 + leapJalali - leapGregorian;
  if (jump - elapsed < 6) elapsed = elapsed - jump + div(jump + 4, 33) * 33;
  let leap = mod(mod(elapsed + 1, 33) - 1, 4);
  if (leap === -1) leap = 4;
  return { leap, gregorianYear, march };
}

function gregorianToDay(year: number, month: number, day: number) {
  const shifted = div(month - 8, 6);
  const value = div((year + shifted + 100100) * 1461, 4) + div(153 * mod(month + 9, 12) + 2, 5) + day - 34840408;
  return value - div(div(year + 100100 + shifted, 100) * 3, 4) + 752;
}

function dayToGregorian(dayNumber: number) {
  let j = 4 * dayNumber + 139361631;
  j += div(div(4 * dayNumber + 183187720, 146097) * 3, 4) * 4 - 3908;
  const i = div(mod(j, 1461), 4) * 5 + 308;
  const day = div(mod(i, 153), 5) + 1;
  const month = mod(div(i, 153), 12) + 1;
  return { year: div(j, 1461) - 100100 + div(8 - month, 6), month, day };
}

export function isSupportedJalaliYear(year: number) {
  return Number.isInteger(year) && year >= JALALI_MIN_YEAR && year <= JALALI_MAX_YEAR;
}

export function isJalaliLeapYear(year: number) {
  return calendar(year).leap === 0;
}

export function jalaliMonthLength(year: number, month: number) {
  if (month <= 6) return 31;
  if (month <= 11) return 30;
  return isJalaliLeapYear(year) ? 30 : 29;
}

export function isValidJalaliDate({ year, month, day }: JalaliDate) {
  return isSupportedJalaliYear(year) && Number.isInteger(month) && month >= 1 && month <= 12
    && Number.isInteger(day) && day >= 1 && day <= jalaliMonthLength(year, month);
}

const pad = (value: number, width: number) => String(value).padStart(width, '0');

// Returns the ISO date (YYYY-MM-DD) of a valid Jalali date, or null.
export function jalaliToIso(date: JalaliDate): string | null {
  if (!isValidJalaliDate(date)) return null;
  const { gregorianYear, march } = calendar(date.year);
  const dayNumber = gregorianToDay(gregorianYear, 3, march) + (date.month - 1) * 31 - div(date.month, 7) * (date.month - 7) + date.day - 1;
  const { year, month, day } = dayToGregorian(dayNumber);
  return `${pad(year, 4)}-${pad(month, 2)}-${pad(day, 2)}`;
}

// Converts an ISO date (YYYY-MM-DD) to its Jalali date, or null when it is invalid
// or outside the supported range.
export function isoToJalali(iso: string): JalaliDate | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!match) return null;
  const [gy, gm, gd] = match.slice(1).map(Number);
  const dayNumber = gregorianToDay(gy, gm, gd);
  const check = dayToGregorian(dayNumber);
  if (check.year !== gy || check.month !== gm || check.day !== gd) return null;
  let year = gy - 621;
  // The supported range plus the year before it, which holds early-March dates.
  if (year < JALALI_MIN_YEAR || year > JALALI_MAX_YEAR + 1) return null;
  const { leap, march } = calendar(year);
  let offset = dayNumber - gregorianToDay(gy, 3, march);
  let result: JalaliDate;
  if (offset >= 0 && offset <= 185) {
    result = { year, month: 1 + div(offset, 31), day: mod(offset, 31) + 1 };
  } else {
    if (offset >= 0) offset -= 186;
    else {
      // Before Farvardin 1: the tail of the previous Jalali year. As in
      // jalaali-js, the leap flag of the current year decides Esfand's length.
      year -= 1;
      offset += 179;
      if (leap === 1) offset += 1;
    }
    result = { year, month: 7 + div(offset, 30), day: mod(offset, 30) + 1 };
  }
  return isValidJalaliDate(result) ? result : null;
}
