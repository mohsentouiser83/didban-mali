'use client';

import { useLayoutEffect, useRef, type ChangeEvent, type ComponentProps, type KeyboardEvent } from 'react';

import { toPersianDigits } from '@/lib/format';
import { normalizeAmount } from '@/lib/journal-format';

import { TextField } from './field';

function display(raw: string) {
  const match = /^([+-]?)(\d*)(?:\.(\d*))?$/.exec(raw);
  if (!match) return toPersianDigits(raw);
  const [, sign, whole, fraction] = match;
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, '٬');
  return toPersianDigits(sign + grouped + (fraction === undefined ? '' : `٫${fraction}`));
}

function visibleOffset(value: string, rawOffset: number) {
  let index = 0;
  let raw = 0;
  while (raw < rawOffset && index < value.length) {
    if (value[index] !== '٬') raw += 1;
    index += 1;
  }
  return index;
}

type Props = Omit<ComponentProps<typeof TextField>, 'onChange' | 'ref' | 'value'> & {
  value: string;
  onValueChange: (value: string) => void;
};

export function AmountField({ value, onValueChange, ...props }: Props) {
  const ref = useRef<HTMLInputElement>(null);
  const offset = useRef<number | null>(null);
  const formatted = display(value);

  useLayoutEffect(() => {
    const input = ref.current;
    if (input && offset.current !== null) {
      const cursor = visibleOffset(formatted, offset.current);
      input.setSelectionRange(cursor, cursor);
      offset.current = null;
    }
  }, [formatted]);

  function change(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const raw = normalizeAmount(input.value);
    const cursor = normalizeAmount(input.value.slice(0, input.selectionStart ?? input.value.length)).length;
    if (raw === value) {
      input.value = formatted;
      const position = visibleOffset(formatted, cursor);
      input.setSelectionRange(position, position);
      return;
    }
    offset.current = cursor;
    onValueChange(raw);
  }

  function deleteAcrossSeparator(event: KeyboardEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const position = input.selectionStart;
    if (position === null || position !== input.selectionEnd || event.altKey || event.metaKey || event.ctrlKey) return;
    const back = event.key === 'Backspace' && formatted[position - 1] === '٬';
    const forward = event.key === 'Delete' && formatted[position] === '٬';
    if (!back && !forward) return;
    const rawPosition = normalizeAmount(formatted.slice(0, position)).length;
    const remove = back ? rawPosition - 1 : rawPosition;
    event.preventDefault();
    offset.current = remove;
    onValueChange(value.slice(0, remove) + value.slice(remove + 1));
  }

  return <TextField {...props} ref={ref} ltr inputMode="decimal" value={formatted} onChange={change} onKeyDown={deleteAcrossSeparator} />;
}
