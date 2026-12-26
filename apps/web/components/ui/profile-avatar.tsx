import { cn } from '@/lib/cn';

export function ProfileAvatar({ name, className }: { name: string; className?: string }) {
  const parts = name.trim().split(/\s+/);
  const initials = parts.length > 1 ? parts[0][0] + parts[1][0] : parts[0].slice(0, 2);
  return <span aria-hidden className={cn('grid size-9 shrink-0 place-items-center rounded-full bg-primary text-xs font-medium text-surface', className)}>
    {initials}
  </span>;
}
