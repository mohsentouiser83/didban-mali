'use client';

import { useLayoutEffect, useRef } from 'react';
import { toPersianDigits } from '@/lib/format';
import { formatScaledAmount, normalizeAmount, scaledAmount } from '@/lib/journal-format';
import { durationInMilliseconds } from './reveal';

export function MetricNumber({ value, count = false }: { value: string; count?: boolean }) {
  const display = useRef<HTMLSpanElement>(null);
  const initial = useRef(value);

  useLayoutEffect(() => {
    const node = display.current;
    if (!node) return;
    node.textContent = value;
    if (value !== initial.current) return;
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const amount = scaledAmount(normalizeAmount(value));
    if (motion.matches || !amount || amount.integer === 0n) return;
    const { integer, places } = amount;
    const duration = durationInMilliseconds(getComputedStyle(node), '--duration-metric-count');
    if (!(duration > 0)) return;
    const start = performance.now();
    let frame: number;
    const finish = () => {
      cancelAnimationFrame(frame);
      node.textContent = value;
    };
    const tick = (now: number) => {
      const progress = Math.max(0, (now - start) / duration);
      if (progress >= 1) return finish();
      const eased = 1 - (1 - progress) ** 3;
      const current = integer * BigInt(Math.round(eased * 10000)) / 10000n;
      node.textContent = count ? toPersianDigits(current.toString()) : formatScaledAmount(current, places);
      frame = requestAnimationFrame(tick);
    };
    node.textContent = '۰';
    frame = requestAnimationFrame(tick);
    motion.addEventListener('change', finish);
    return () => {
      motion.removeEventListener('change', finish);
      cancelAnimationFrame(frame);
    };
  }, [value, count]);

  return (
    <span className="inline-grid">
      <span className="col-start-1 row-start-1 opacity-0 print:opacity-100">{value}</span>
      <span ref={display} aria-hidden className="col-start-1 row-start-1 print:hidden">{value}</span>
    </span>
  );
}
