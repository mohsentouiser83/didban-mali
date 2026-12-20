'use client';

import { UploadSimpleIcon } from '@phosphor-icons/react/dist/csr/UploadSimple';
import { useState, type InputHTMLAttributes, type Ref } from 'react';

import { cn } from '@/lib/cn';

export function FileInput({ className, ref, onChange, disabled, ...props }: Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'value'> & { ref?: Ref<HTMLInputElement> }) {
  const [names, setNames] = useState<string[]>([]);
  return (
    <div className={cn(className, 'relative flex min-w-0 items-center gap-3 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-primary',
      disabled ? 'cursor-not-allowed bg-canvas text-muted' : 'cursor-pointer', props['aria-invalid'] && 'border-danger bg-danger-soft')}>
      <span className="inline-flex shrink-0 items-center gap-1.5 rounded-control bg-surface px-2.5 py-1 text-sm font-medium text-foreground">
        <UploadSimpleIcon aria-hidden size={16} /> انتخاب فایل
      </span>
      <bdi className="min-w-0 flex-1 wrap-anywhere py-1 text-sm text-muted">
        {names.length ? names.join('، ') : 'فایلی انتخاب نشده است'}
      </bdi>
      <input {...props} ref={ref} type="file" disabled={disabled} onChange={event => {
        setNames(Array.from(event.target.files ?? [], file => file.name));
        onChange?.(event);
      }} className="absolute inset-0 size-full cursor-pointer opacity-0 disabled:cursor-not-allowed" />
    </div>
  );
}
