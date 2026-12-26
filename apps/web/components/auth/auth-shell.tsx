import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
import type { ReactNode } from 'react';

import { IconCredits } from '@/components/ui/icon-credits';

// Narrow, centered surface for setup and sign-in; fits mobile widths.
export function AuthShell({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <main className="flex min-h-dvh items-center justify-center px-5 py-10">
      <div className="w-full max-w-md motion-safe:animate-page-reveal">
        <div className="mb-6 flex items-center justify-center gap-2">
          <ShieldCheckIcon aria-hidden size={28} className="text-primary" />
          <span className="text-base font-medium">دیدبان مالی</span>
        </div>
        <section className="rounded-summary bg-surface p-4 md:p-5">
          <h1 className="text-2xl font-semibold leading-snug">{title}</h1>
          <p className="mt-1 mb-6 text-sm text-muted">{description}</p>
          {children}
        </section>
        <IconCredits />
      </div>
    </main>
  );
}
