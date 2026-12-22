'use client';

import { usePathname } from 'next/navigation';
import { useLayoutEffect, useRef, type ReactNode } from 'react';
import { areTreasuryTabRoutes } from '@/lib/treasury-navigation';

const pageReveal = 'motion-safe:animate-page-reveal';
const tabReveal = 'motion-safe:animate-content-reveal';

export function WorkspaceMain({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const previousPath = useRef(pathname);
  const mainRef = useRef<HTMLElement>(null);

  useLayoutEffect(() => {
    const main = mainRef.current;
    if (!main || previousPath.current === pathname) return;
    const revealClass = areTreasuryTabRoutes(previousPath.current, pathname) ? tabReveal : pageReveal;
    previousPath.current = pathname;

    // Restart the shared CSS animation without remounting persistent layouts or forms.
    main.classList.remove(pageReveal, tabReveal);
    void getComputedStyle(main).animationName;
    main.classList.add(revealClass);
  }, [pathname]);

  return (
    <main ref={mainRef} className="flex min-w-0 flex-col gap-4 px-4 py-4 motion-safe:animate-page-reveal sm:px-6 sm:py-5 2xl:px-8">
      {children}
    </main>
  );
}
