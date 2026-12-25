'use client';

import { useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { cn } from '@/lib/cn';
import { ViewTabs } from './selection';

type Section = { value: string; label: string; content: ReactNode };

export function SectionTabs({ label, sections, initialValue, value, onChange }: {
  label: string;
  sections: readonly Section[];
  initialValue?: string;
  value?: string;
  onChange?: (value: string) => void;
}) {
  const id = useId();
  const available = sections.filter(section => section.content != null && section.content !== false);
  const [selected, setSelected] = useState(initialValue);
  const active = available.find(section => section.value === (value ?? selected))?.value ?? available[0]?.value;
  if (!active) return null;

  return <div className="min-w-0 space-y-4">
    {available.length > 1 && <ViewTabs label={label} value={active} options={available} onChange={onChange ?? setSelected} panelIdPrefix={id}/>}
    {available.map(section => <div key={section.value} hidden={section.value !== active}
      className={available.length > 1 && section.value === active ? 'motion-safe:animate-content-reveal' : undefined}
      role={available.length > 1 ? 'tabpanel' : undefined}
      id={`${id}-panel-${section.value}`} aria-labelledby={available.length > 1 ? `${id}-tab-${section.value}` : undefined}>
      <div className="min-w-0 space-y-4">{section.content}</div>
    </div>)}
  </div>;
}

const revealClass = 'motion-safe:animate-content-reveal';

/** Reveals controlled tab content on selection changes while preserving mounted controls. */
export function TabContent({ value, children, className }: { value: string; children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const previous = useRef(value);

  useLayoutEffect(() => {
    const panel = ref.current;
    if (!panel || previous.current === value) return;
    previous.current = value;

    panel.classList.remove(revealClass);
    void getComputedStyle(panel).animationName;
    panel.classList.add(revealClass);
  }, [value]);

  return <div ref={ref} className={cn('min-w-0', revealClass, className)}>{children}</div>;
}
