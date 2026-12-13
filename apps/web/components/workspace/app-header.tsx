import { ShieldCheckIcon } from '@phosphor-icons/react/dist/ssr';
import Link from 'next/link';
import type { ReactNode } from 'react';

import type { User } from '@/lib/api/types';

import { SignOutButton } from './sign-out-button';

export function AppHeader({ user, company, period, actions }: { user?: User; company?: ReactNode; period?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="sticky top-0 z-10 border-b border-border bg-surface/95 backdrop-blur">
      <div className="mx-auto flex min-h-16 max-w-7xl flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2 md:px-7">
        <Link href="/" className="flex min-h-11 items-center gap-2 rounded-control">
          <ShieldCheckIcon aria-hidden size={24} weight="duotone" className="text-primary" />
          <span className="text-base font-medium">دیدبان مالی</span>
        </Link>
        {company ? <div className="min-w-0 max-w-[50%]">{company}</div> : null}
        {period}
        {user ? (
          <div className="ms-auto flex items-center gap-2">
            {actions}
            <span className="max-w-40 truncate text-xs text-muted max-md:hidden">{user.display_name}</span>
            <SignOutButton />
          </div>
        ) : null}
      </div>
    </header>
  );
}
