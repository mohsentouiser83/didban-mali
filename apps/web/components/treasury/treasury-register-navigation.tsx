'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { ViewTabs } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { isPettyCashPath, treasuryGroups, type TreasuryPath } from '@/lib/treasury-navigation';

export function TreasuryRegisterNavigation({ current }: { current: string }) {
  const { company, can } = useCompany();
  const router = useRouter();
  const params = useSearchParams();
  const group = treasuryGroups(can).find(group => group.registers.some(register => register.path === current));
  const active = group?.registers.find(register => register.path === current);
  if (!group || !active || group.registers.length < 2) return null;

  const pettyRegisters = group.registers.filter(register => isPettyCashPath(register.path));
  const pettyEntry = pettyRegisters[0];
  const inPettyCash = isPettyCashPath(current);
  const options = group.registers.filter(register => !isPettyCashPath(register.path))
    .map(register => ({ value: register.path, label: register.label }));
  if (pettyEntry) options.push({ value: pettyEntry.path, label: 'تنخواه' });

  function navigate(path: TreasuryPath) {
    const query = new URLSearchParams();
    const date = params.get('as_of');
    if (date && (path === 'receivables' || path === 'payables' || path === 'liquidity' || path === 'liquidity/forecast')) {
      query.set('as_of', date);
    }
    router.push(`/companies/${company.company_id}/treasury/${path}${query.size ? `?${query}` : ''}`);
  }

  return <div className="flex w-full min-w-0 flex-col gap-3">
    <ViewTabs label={group.label} options={options} value={inPettyCash && pettyEntry ? pettyEntry.path : active.path} onChange={navigate} />
    {inPettyCash && pettyRegisters.length > 1 && <ViewTabs label="عملیات تنخواه"
      options={pettyRegisters.map(register => ({ value: register.path, label: register.label }))}
      value={active.path} onChange={navigate} />}
  </div>;
}
