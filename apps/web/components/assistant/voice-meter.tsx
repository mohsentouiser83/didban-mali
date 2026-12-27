import { useEffect, useState } from 'react';
import { toPersianDigits } from '@/lib/format';

const barCount = 144;

export function VoiceDuration({ seconds }: { seconds: number }) {
  const minutes = Math.floor(seconds / 60).toString().padStart(2, '0');
  const remainder = (seconds % 60).toString().padStart(2, '0');
  return <span dir="ltr" className="shrink-0 text-sm font-medium tabular-nums text-foreground">
    {toPersianDigits(`${minutes}:${remainder}`)}
  </span>;
}

export function VoiceMeter({ startedAt, analyser }: { startedAt: number; analyser?: AnalyserNode }) {
  const [seconds, setSeconds] = useState(0);
  const [levels, setLevels] = useState<number[]>(() => Array(barCount).fill(0));

  useEffect(() => {
    const samples = new Float32Array(analyser?.fftSize ?? 0);
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    const timer = window.setInterval(() => {
      setSeconds(Math.floor((performance.now() - startedAt) / 1000));
      if (!analyser || reduced.matches) return;
      analyser.getFloatTimeDomainData(samples);
      const power = samples.reduce((sum, sample) => sum + sample * sample, 0) / samples.length;
      const level = Math.min(1, Math.sqrt(power) * 8);
      setLevels(previous => [...previous.slice(1), level]);
    }, 100);
    return () => window.clearInterval(timer);
  }, [startedAt, analyser]);

  return <>
    <span role="status" className="flex items-center gap-2">
      <span className="size-2.5 rounded-full bg-accent motion-safe:animate-pulse" aria-hidden />
      <span className="sr-only">در حال ضبط صدا</span>
    </span>
    <VoiceDuration seconds={seconds} />
    {analyser && <span aria-hidden dir="ltr" className="flex h-8 min-w-0 flex-1 items-center justify-end gap-0.5 overflow-hidden motion-reduce:hidden">
      {levels.map((level, index) => <span key={index}
        className="h-7 w-[3px] shrink-0 rounded-full bg-primary motion-safe:transition-transform motion-control"
        style={{ transform: `scaleY(${0.12 + level * 0.88})` }} />)}
    </span>}
    <span aria-hidden className={analyser ? 'hidden flex-1 text-center text-sm text-primary motion-reduce:block' : 'flex-1 text-center text-sm text-primary'}>در حال ضبط</span>
  </>;
}
