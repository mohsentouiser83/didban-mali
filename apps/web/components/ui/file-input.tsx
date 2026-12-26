'use client';

import { UploadMinimalisticIcon as UploadSimpleIcon } from '@solar-icons/react/linear/upload-minimalistic';
import { useState, type InputHTMLAttributes, type Ref } from 'react';

import { cn } from '@/lib/cn';
import { useReveal } from './reveal';

export function FileInput({ className, ref, onChange, disabled, ...props }: Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'value'> & { ref?: Ref<HTMLInputElement> }) {
  const [names, setNames] = useState<string[]>([]);
  const fileLabel = names.length ? names.join('، ') : 'فایلی انتخاب نشده است';
  const filename = useReveal<HTMLElement>(fileLabel);
  return (
    <div className={cn(className, 'group relative flex min-w-0 items-center gap-3 motion-surface focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-primary',
      disabled ? 'cursor-not-allowed border-border bg-canvas text-muted' : 'cursor-pointer hover:border-primary focus-within:border-primary', props['aria-invalid'] && 'border-danger bg-danger-soft hover:border-danger focus-within:border-danger focus-within:outline-danger')}>
      <span className={cn('inline-flex shrink-0 items-center gap-1.5 rounded-control bg-primary-soft px-2.5 py-1 text-sm font-medium text-primary motion-press',
        !disabled && 'group-hover:bg-field-hover group-hover:text-primary-hover motion-safe:group-active:scale-(--scale-pressed) motion-safe:group-active:duration-(--duration-press)')}>
        <UploadSimpleIcon aria-hidden size={16} /> انتخاب فایل
      </span>
      <bdi ref={filename} className="min-w-0 flex-1 wrap-anywhere py-1 text-sm text-muted">
        {fileLabel}
      </bdi>
      <input {...props} ref={ref} type="file" disabled={disabled} onChange={event => {
        setNames(Array.from(event.target.files ?? [], file => file.name));
        onChange?.(event);
      }} className="absolute inset-0 size-full cursor-pointer opacity-0 disabled:cursor-not-allowed" />
    </div>
  );
}
