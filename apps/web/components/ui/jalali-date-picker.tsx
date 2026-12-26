'use client';

import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { AltArrowLeftIcon as CaretLeftIcon } from '@solar-icons/react/linear/alt-arrow-left';
import { AltArrowRightIcon as CaretRightIcon } from '@solar-icons/react/linear/alt-arrow-right';
import { useState } from 'react';

import { toPersianDigits } from '@/lib/format';
import { isoToJalali, jalaliMonthLength, jalaliToIso, JALALI_MAX_YEAR, JALALI_MIN_YEAR } from '@/lib/jalali';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

import { Button } from './button';
import { Dialog } from './dialog';
import { useReveal } from './reveal';

const months = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند'];
const weekdays = ['ش', 'ی', 'د', 'س', 'چ', 'پ', 'ج'];

export function JalaliDatePicker({ inputId, label, disabled }: { inputId: string; label: string; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const [year, setYear] = useState(1405);
  const [month, setMonth] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);
  const days = useReveal<HTMLDivElement>(`${year}-${month}`);

  function launch() {
    const input = document.getElementById(inputId) as HTMLInputElement | null;
    const iso = journalDateToIso(input?.value ?? '');
    const today = journalDateToIso(journalDateInput());
    const date = isoToJalali(iso ?? today ?? '') ?? { year: 1405, month: 1, day: 1 };
    setYear(date.year);
    setMonth(date.month);
    setSelected(iso);
    setOpen(true);
  }

  function shift(offset: number) {
    const total = year * 12 + month - 1 + offset;
    const nextYear = Math.floor(total / 12);
    if (nextYear < JALALI_MIN_YEAR || nextYear > JALALI_MAX_YEAR) return;
    setYear(nextYear);
    setMonth(total % 12 + 1);
  }

  function choose(day: number) {
    const iso = jalaliToIso({ year, month, day });
    const input = document.getElementById(inputId) as HTMLInputElement | null;
    if (iso && input) {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
      setter?.call(input, journalDateInput(iso));
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }
    setOpen(false);
  }

  const first = jalaliToIso({ year, month, day: 1 });
  const offset = first ? (new Date(`${first}T00:00:00Z`).getUTCDay() + 1) % 7 : 0;
  const dayCount = jalaliMonthLength(year, month);

  return (
    <>
      <Button variant="ghost" className="absolute end-0 top-0 px-0" aria-label={`انتخاب ${label}`} aria-haspopup="dialog"
        disabled={disabled} onClick={launch} icon={<CalendarBlankIcon size={20} aria-hidden />} />
      <Dialog open={open} onClose={() => setOpen(false)} title={label}>
        <div className="grid gap-3">
          <div className="flex items-center justify-between gap-1">
            <Button variant="ghost" onClick={() => shift(-12)} disabled={year === JALALI_MIN_YEAR} aria-label="سال قبل" className="px-2">{toPersianDigits(String(year - 1))}</Button>
            <Button variant="ghost" onClick={() => shift(-1)} disabled={year === JALALI_MIN_YEAR && month === 1} aria-label="ماه قبل" className="px-0" icon={<CaretRightIcon size={18} aria-hidden />} />
            <span className="flex-1 text-center font-medium" aria-live="polite">{months[month - 1]} {toPersianDigits(String(year))}</span>
            <Button variant="ghost" onClick={() => shift(1)} disabled={year === JALALI_MAX_YEAR && month === 12} aria-label="ماه بعد" className="px-0" icon={<CaretLeftIcon size={18} aria-hidden />} />
            <Button variant="ghost" onClick={() => shift(12)} disabled={year === JALALI_MAX_YEAR} aria-label="سال بعد" className="px-2">{toPersianDigits(String(year + 1))}</Button>
          </div>
          <div ref={days} className="grid grid-cols-7 gap-1 text-center">
            {weekdays.map(day => <span key={day} className="text-xs text-muted">{day}</span>)}
            {Array.from({ length: offset }, (_, i) => <span key={`empty-${i}`} aria-hidden />)}
            {Array.from({ length: dayCount }, (_, i) => {
              const day = i + 1;
              const iso = jalaliToIso({ year, month, day });
              const chosen = iso === selected;
              return <Button key={day} variant={chosen ? 'primary' : 'ghost'} className="min-w-0 px-0" aria-pressed={chosen} data-initial-focus={chosen || undefined}
                aria-label={`${toPersianDigits(String(day))} ${months[month - 1]} ${toPersianDigits(String(year))}`} onClick={() => choose(day)}>{toPersianDigits(String(day))}</Button>;
            })}
          </div>
        </div>
      </Dialog>
    </>
  );
}
