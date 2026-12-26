import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import type { ReactNode } from 'react';

import type { Company, User } from '@/lib/api/types';

import { AccountMenu } from './account-menu';

export function AppHeader({ user, activeCompany, company, companyHref = '/', period, actions, navigation }: {
  user?: User;
  activeCompany?: Company;
  company?: ReactNode;
  companyHref?: string;
  period?: ReactNode;
  actions?: ReactNode;
  navigation?: ReactNode;
}) {
  return (
    <header className="sticky top-0 z-10 border-b border-border bg-surface/95 backdrop-blur-xl">
      <div className="mx-auto flex min-h-16 flex-col justify-center gap-1 px-4 py-1.5 sm:px-6 md:h-[63px] md:flex-row md:items-center md:gap-4 md:py-0 2xl:px-8">
        <div className="flex min-w-0 flex-1 items-center gap-2 md:flex-initial md:gap-3">
          {navigation}
          <Link href={companyHref} aria-label="دیدبان مالی" className="group flex min-h-11 shrink-0 items-center gap-2.5 rounded-control">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary text-surface motion-safe:transition-transform motion-control motion-safe:group-hover:scale-105">
              <ShieldCheckIcon aria-hidden size={24} />
            </span>
            <span className="hidden leading-tight sm:block">
              <span className="block text-base font-medium">دیدبان مالی</span>
              {activeCompany && <span className="block text-xs text-muted">میز کار شرکت</span>}
            </span>
          </Link>
          {company && <div className="min-w-0 flex-1 md:w-auto md:max-w-56">{company}</div>}
        </div>
        {(period || user) && (
          <div className="flex min-w-0 flex-wrap items-center gap-2 md:flex-1 md:flex-nowrap md:gap-4">
            {period}
            {user && (
              <div className="ms-auto flex shrink-0 items-center gap-1 sm:gap-2">
                {actions}
                <AccountMenu user={user} company={activeCompany} />
              </div>
            )}
          </div>
        )}
      </div>
    </header>
  );
}
