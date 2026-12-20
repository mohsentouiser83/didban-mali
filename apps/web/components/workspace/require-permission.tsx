'use client';

import { LockKeyIcon } from '@phosphor-icons/react/dist/csr/LockKey';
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
  action,
  children,
}: {
  module: string;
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
  if (!can(module, action)) {
    return (
      <Panel>
        <EmptyState
          icon={<LockKeyIcon size={40} weight="duotone" />}
          title="دسترسی ندارید"
          description="برای این بخش مجوز لازم را ندارید. از مالک شرکت یا مدیر مالی بخواهید دسترسی شما را بررسی کند."
        />
      </Panel>
    );
  }
  return <>{children}</>;
}
