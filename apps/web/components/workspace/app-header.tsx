'use client';

import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { createContext, useContext, type ReactNode } from 'react';

import type { Company, User } from '@/lib/api/types';
import { cn } from '@/lib/cn';

import { AccountMenu } from './account-menu';

export const WorkspaceHeaderContext = createContext<{
  tabs: ReactNode;
  chat: boolean;
  startPage: ReactNode;
} | null>(null);

export function AppHeader({ user, activeCompany, company, companyHref = '/', period, actions, navigation }: {
  user?: User;
  activeCompany?: Company;
  company?: ReactNode;
  companyHref?: string;
  period?: ReactNode;
  actions?: ReactNode;
  navigation?: ReactNode;
}) {
  const workspace = useContext(WorkspaceHeaderContext);
  return (
    <header className="sticky top-0 z-10 border-b border-border bg-surface/95 backdrop-blur-xl">
      <div className={cn('mx-auto flex min-h-16 flex-col justify-center gap-1 px-4 py-1.5 sm:px-6 md:h-[63px] md:flex-row md:items-center md:gap-4 md:py-0 2xl:px-8',
        workspace && 'max-md:pb-0',
        workspace && !workspace.chat && 'max-md:grid max-md:grid-cols-[minmax(0,1fr)_auto] max-md:items-center max-md:gap-x-2')}>
        <div className={cn('flex min-w-0 flex-1 items-center gap-2 md:flex-initial md:gap-3', workspace && 'md:shrink')}>
          {!workspace?.chat && navigation}
          <Link href={companyHref} aria-label="دیدبان مالی" className={cn('group flex min-h-11 shrink-0 items-center gap-2.5 rounded-control',
            workspace && !workspace.chat && 'max-md:hidden')}>
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary text-surface motion-safe:transition-transform motion-control motion-safe:group-hover:scale-105">
              <ShieldCheckIcon aria-hidden size={24} />
            </span>
            <span className={workspace ? 'hidden leading-tight xl:block' : 'hidden leading-tight sm:block'}>
              <span className="block text-base font-medium">دیدبان مالی</span>
              {activeCompany && <span className="block text-xs text-muted">میز کار شرکت</span>}
            </span>
          </Link>
          {company && <div className={cn('min-w-0 flex-1 md:w-auto md:max-w-56', workspace && 'md:max-w-36 lg:max-w-48 xl:max-w-56')}>{company}</div>}
        </div>
        {(period || user) && (
          <div className={cn('flex min-w-0 flex-wrap items-center gap-2 md:flex-1 md:flex-nowrap md:gap-3',
            workspace && 'md:self-stretch', workspace?.chat && 'max-sm:gap-0', workspace && !workspace.chat && 'max-md:contents')}>
            {workspace ? <div className="col-span-2 row-start-2 flex min-w-0 flex-wrap items-center gap-1 md:h-full md:flex-nowrap md:gap-2">
              {workspace.tabs}
              {!workspace.chat && period}
            </div> : period}
            {user && (
              <div className={cn('ms-auto flex shrink-0 items-center gap-1 sm:gap-2', workspace?.chat && 'max-sm:gap-0')}>
                {actions}
                <AccountMenu user={user} company={activeCompany} startPage={workspace?.startPage} />
              </div>
            )}
          </div>
        )}
      </div>
    </header>
  );
}
