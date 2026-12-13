import { ShieldCheckIcon } from '@phosphor-icons/react/dist/ssr';

// Fixed workspace header. The active company and period join it with the
// companies and periods work packages; nothing is shown until they exist.
export function AppHeader() {
  return (
    <header className="sticky top-0 z-10 border-b border-border bg-surface/95 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-2 px-5 md:px-7">
        <ShieldCheckIcon aria-hidden size={24} weight="duotone" className="text-primary" />
        <span className="text-base font-medium">دیدبان مالی</span>
      </div>
    </header>
  );
}
