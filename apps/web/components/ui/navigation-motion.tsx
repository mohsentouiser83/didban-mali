'use client';

import NextLink, { useLinkStatus } from 'next/link';
import { useRouter as useNextRouter } from 'next/navigation';
import { createContext, useContext, useMemo, useTransition, type ComponentProps, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

const NavigationContext = createContext<React.TransitionStartFunction | null>(null);

/** The transition belongs to the application, even when its trigger is a closing overlay. */
export function NavigationMotion({ children }: { children: ReactNode }) {
  const [pending, start] = useTransition();
  return <NavigationContext.Provider value={start}>
    {children}
    <div role="status" data-pending={pending}
      className="motion-route-status pointer-events-none fixed bottom-5 left-1/2 z-50 -translate-x-1/2 rounded-full bg-primary-soft px-4 py-1.5 text-sm font-medium text-primary shadow-overlay">
      در حال بارگذاری
    </div>
  </NavigationContext.Provider>;
}

function LinkStatus() {
  const { pending } = useLinkStatus();
  return pending ? <span hidden data-navigation-pending /> : null;
}

export function NavigationLink({ children, className, ...props }: ComponentProps<typeof NextLink>) {
  return <NextLink {...props} className={cn('motion-link', className)}>
    {children}
    <LinkStatus />
  </NextLink>;
}

export function useNavigationRouter() {
  const router = useNextRouter();
  const start = useContext(NavigationContext);
  return useMemo(() => {
    if (!start) return router;
    return {
      ...router,
      push: (...args: Parameters<typeof router.push>) => start(() => router.push(...args)),
      replace: (...args: Parameters<typeof router.replace>) => start(() => router.replace(...args)),
    };
  }, [router, start]);
}
