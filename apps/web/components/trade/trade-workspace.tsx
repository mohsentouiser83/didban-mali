'use client';

import { Button } from '@/components/ui/button';
import { redirect, useSearchParams } from 'next/navigation';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { errorMessage } from '@/lib/api/messages';
import { invoiceSources, type RegisterMode } from '@/lib/trade-navigation';
import { InvoiceRegisterView } from './invoice-register-view';

export function TradeWorkspace({ mode = 'invoices' }: { mode?: RegisterMode }) {
  const { company: { company_id: id }, can, access, loading, error, reload } = useCompany();
  const requested = useSearchParams().get('kind');
  const kind = mode === 'returnSources' && (requested === 'purchase' || requested === 'sale') ? requested : undefined;
  if (!access && loading) return <SkeletonRows />;
  if (!access) return <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} />;
  const sources = invoiceSources(can, mode).filter(source => !kind || source.kind === kind);
  if (!sources.length) return <EmptyState title="به این فهرست دسترسی ندارید." />;
  if (mode === 'invoices') {
    const path = sources[0].kind === 'purchase' ? 'purchases' : 'sales';
    redirect(`/companies/${id}/${path}/invoices`);
  }
  return <InvoiceRegisterView mode={mode} kind={kind} />;
}
