'use client';

import { createContext, useCallback, useContext, useMemo, type ReactNode } from 'react';

import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import type { Company, CompanyAccess } from '@/lib/api/types';

// The caller's current access in the active company. The UI uses it only to
// choose what to show; the server rechecks every request.

type CompanyContextValue = {
  company: Company;
  userId: string;
  access: CompanyAccess | undefined;
  loading: boolean;
  error: unknown;
  reload: () => void;
  can: (module: string, action: string) => boolean;
};

const CompanyContext = createContext<CompanyContextValue | null>(null);

export function CompanyAccessProvider({
  company,
  userId,
  children,
}: {
  company: Company;
  userId: string;
  children: ReactNode;
}) {
  const resource = useResource(`access:${company.company_id}`, (signal) =>
    accessApi.myAccess(company.company_id, { signal }),
  );
  const access = resource.data;

  const granted = useMemo(
    () => new Set((access?.permissions ?? []).map((permission) => `${permission.module}.${permission.action}`)),
    [access],
  );
  const can = useCallback((module: string, action: string) => granted.has(`${module}.${action}`), [granted]);

  const value = useMemo(
    () => ({ company, userId, access, loading: resource.loading, error: resource.error, reload: resource.reload, can }),
    [company, userId, access, resource.loading, resource.error, resource.reload, can],
  );
  return <CompanyContext.Provider value={value}>{children}</CompanyContext.Provider>;
}

export function useCompany() {
  const value = useContext(CompanyContext);
  if (!value) throw new Error('useCompany must be used inside CompanyAccessProvider');
  return value;
}
