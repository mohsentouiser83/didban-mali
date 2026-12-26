'use client';

import { useSearchParams } from 'next/navigation';
import { startTransition, useContext, useOptimistic } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { ViewTabs } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { RegisterIndicator } from '@/components/workspace/workspace-main';
import { treasuryGroups, type TreasuryPath } from '@/lib/treasury-navigation';

export function TreasuryRegisterNavigation({ current }: { current: string }) {
  const { company, can } = useCompany();
  const router = useRouter();
  const params = useSearchParams();
  const indicator = useContext(RegisterIndicator);
  const [target, setTarget] = useOptimistic(current);
  const group = treasuryGroups(can).find(group => group.registers.some(register => register.path === current));
  const active = group?.registers.find(register => register.path === current);
  if (!group || !active || group.registers.length < 2) return null;

  const options = group.registers.map(register => ({ value: register.path, label: register.label }));

  function navigate(path: TreasuryPath) {
    const query = new URLSearchParams();
    const date = params.get('as_of');
    if (date && (path === 'liquidity' || path === 'liquidity/forecast')) {
      query.set('as_of', date);
    }
    startTransition(() => {
      setTarget(path);
      router.push(`/companies/${company.company_id}/treasury/${path}${query.size ? `?${query}` : ''}`);
    });
  }

  return <div data-treasury-registers className="flex w-full min-w-0 flex-col gap-3">
    <ViewTabs label={group.label} options={options} value={active.path} onChange={navigate}
      indicatorValue={target} routeIndicator={indicator} />
  </div>;
}
