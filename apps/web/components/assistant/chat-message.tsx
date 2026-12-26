import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
import type { ReactNode } from 'react';
import { ProfileAvatar } from '@/components/ui/profile-avatar';

export function UserMessage({ name, children, channel }: { name: string; children: ReactNode; channel?: string | null }) {
  return <div className="flex items-end gap-2 sm:gap-3 motion-safe:animate-page-reveal">
    <ProfileAvatar name={name} className="size-8 sm:size-9" />
    <div className="max-w-[min(80%,38rem)] rounded-3xl rounded-ee-md bg-primary-soft px-4 py-2.5 text-base leading-7 whitespace-pre-wrap wrap-anywhere">
      <span className="sr-only">{name} </span>
      {children}
      {channel && channel !== 'application' && <span className="block text-xs text-muted">{channel === 'telegram' ? 'تلگرام' : 'بله'}</span>}
    </div>
  </div>;
}

export function AssistantMessage({ children }: { children: ReactNode }) {
  return <div className="flex flex-row-reverse items-end gap-2 sm:gap-3 motion-safe:animate-page-reveal">
    <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full bg-analytical text-surface sm:size-9">
      <ShieldCheckIcon size={21} />
    </span>
    <div className="min-w-0 max-w-[min(88%,42rem)] space-y-3 rounded-3xl rounded-es-md border border-border bg-surface px-4 py-3 leading-7 wrap-anywhere sm:px-5 sm:py-4">
      <span className="sr-only">دیدبان مالی </span>
      {children}
    </div>
  </div>;
}
