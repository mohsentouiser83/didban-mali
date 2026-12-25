'use client';

import { createContext, useCallback, useContext, useEffect, useMemo, type ReactNode } from 'react';

import { ReadScopeContext, useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import type { Company, CompanyAccess } from '@/lib/api/types';
import { rememberCompany } from '@/lib/last-company';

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
  initialAccess,
  children,
}: {
  company: Company;
  userId: string;
  initialAccess?: CompanyAccess;
  children: ReactNode;
}) {
  // The enclosing server layout has already checked current company access.
  useEffect(() => {
    rememberCompany(userId, company.company_id);
  }, [userId, company.company_id]);

  const resource = useResource(`access:${company.company_id}`, (signal) =>
    accessApi.myAccess(company.company_id, { signal }),
    initialAccess,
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
  const scope = useMemo(() => access ? new Map() : null, [access]);
  return <CompanyContext.Provider value={value}>
    <ReadScopeContext.Provider value={scope}>{children}</ReadScopeContext.Provider>
  </CompanyContext.Provider>;
}

export function useCompany() {
  const value = useContext(CompanyContext);
  if (!value) throw new Error('useCompany must be used inside CompanyAccessProvider');
  return value;
}

export function useOptionalCompany() {
  return useContext(CompanyContext);
}
