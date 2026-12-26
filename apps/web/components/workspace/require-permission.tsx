'use client';

import { LockKeyholeIcon as LockKeyIcon } from '@solar-icons/react/line-duotone/lock-keyhole';
import type { ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { errorMessage } from '@/lib/api/messages';

import { useCompany } from './company-access-provider';

// Render a page only when the caller holds its permission. The server enforces
// the same permission on every request behind the page.
export function RequirePermission({
  module,
  alternativeModule,
  action,
  children,
}: {
  module: string;
  alternativeModule?: string;
  action: string;
  children: ReactNode;
}) {
  const { access, loading, error, reload, can } = useCompany();
  if (!access && loading) {
    return (
      <Panel>
        <SkeletonRows rows={5} />
      </Panel>
    );
  }
  if (!access) {
    return (
      <Panel>
        <ErrorState
          message={errorMessage(error)}
          action={
            <Button variant="secondary" onClick={reload}>
              تلاش دوباره
            </Button>
          }
        />
      </Panel>
    );
  }
  if (!can(module, action) && !(alternativeModule && can(alternativeModule, action))) {
    return (
      <Panel>
        <EmptyState
          icon={<LockKeyIcon size={40} />}
          title="دسترسی ندارید"
          description="برای این بخش مجوز لازم را ندارید. از مالک شرکت یا مدیر مالی بخواهید دسترسی شما را بررسی کند."
        />
      </Panel>
    );
  }
  return <>{children}</>;
}
