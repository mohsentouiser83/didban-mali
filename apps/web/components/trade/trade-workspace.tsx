'use client';

import { Button } from '@/components/ui/button';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { errorMessage } from '@/lib/api/messages';
import { invoiceSources } from '@/lib/trade-navigation';
import { InvoiceRegisterView } from './invoice-register-view';

export function TradeWorkspace({ returns = false }: { returns?: boolean }) {
  const { can, access, loading, error, reload } = useCompany();
  if (!access && loading) return <SkeletonRows />;
  if (!access) return <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} />;
  if (!invoiceSources(can, returns).length) return <EmptyState title="به این فهرست دسترسی ندارید." />;
  return <InvoiceRegisterView returns={returns} />;
}
