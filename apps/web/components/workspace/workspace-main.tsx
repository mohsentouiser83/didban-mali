'use client';

import { usePathname } from 'next/navigation';
import { createContext, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { revealSurface } from '@/components/ui/reveal';
import type { IndicatorPosition, RouteIndicator } from '@/components/ui/selection';
import { areTreasuryTabRoutes } from '@/lib/treasury-navigation';

export const RegisterIndicator = createContext<RouteIndicator | null>(null);

export function WorkspaceMain({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [previousPath, setPreviousPath] = useState(pathname);
  const mainRef = useRef<HTMLElement>(null);
  const position = useRef<IndicatorPosition | null>(null);
  const previousRegister = areTreasuryTabRoutes(previousPath, pathname)
    ? previousPath.split('/treasury/')[1]
    : undefined;

  useLayoutEffect(() => {
    const main = mainRef.current;
    if (!main || previousPath === pathname) return;
    const switchingTabs = previousRegister !== undefined;
    setPreviousPath(pathname);

    // A route change replaces the tab strip. Restore focus to the selected tab
    // in the innermost register group unless another control already has focus.
    if (switchingTabs && document.activeElement === document.body) {
      const registers = main.querySelector('[data-treasury-registers]');
      const selected = registers?.querySelectorAll<HTMLButtonElement>('[role="tab"][aria-selected="true"]');
      selected?.item(selected.length - 1)?.focus({ preventScroll: true });
    }

    revealSurface(main, switchingTabs ? 'content' : 'page');
  }, [pathname, previousPath, previousRegister]);

  return (
    <main ref={mainRef} className="motion-workspace motion-safe:animate-page-reveal flex min-h-[calc(100dvh-6.5rem)] min-w-0 flex-col gap-4 px-4 py-4 sm:px-6 sm:py-5 md:min-h-[calc(100dvh-4rem)] 2xl:px-8">
      <RegisterIndicator.Provider value={{ previous: previousRegister, position }}>{children}</RegisterIndicator.Provider>
    </main>
  );
}
