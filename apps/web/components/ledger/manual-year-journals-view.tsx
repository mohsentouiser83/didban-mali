'use client';

import { NotebookIcon } from '@phosphor-icons/react/dist/csr/Notebook';
import { useState } from 'react';
import { FiscalCloseView } from './fiscal-close-view';
import { OpeningBalancesView } from './opening-balances-view';
import { PageHeader } from '@/components/ui/page-header';
import { ViewTabs } from '@/components/ui/selection';
import { TabContent } from '@/components/ui/section-tabs';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';

type View = 'opening' | 'closing';

export function ManualYearJournalsView() {
  const { can, access } = useCompany();
  const { period, loading } = useCompanyPeriod();
  const [selected, setSelected] = useState<View>('opening');
  const tabs: { value: View; label: string }[] = [];
  if (can('journals', 'create')) tabs.push({ value: 'opening', label: 'افتتاحیه' });
  if (access?.branch_scope === 'all' && ['periods', 'payroll', 'reports', 'reconciliation'].every(module => can(module, 'view'))) {
    tabs.push({ value: 'closing', label: 'اختتامیه' });
  }
  const view = tabs.find(tab => tab.value === selected)?.value ?? tabs[0]?.value;
  return <>
    <PageHeader icon={<NotebookIcon size={24} />} title="افتتاحیه و اختتامیه" />
    {!view ? <ErrorState message="مجوز دسترسی به افتتاحیه یا اختتامیه را ندارید." /> : <>
      {tabs.length > 1 ? <ViewTabs label="اسناد ابتدا و پایان سال" value={view} options={tabs} onChange={setSelected} /> : null}
      <TabContent value={view}>
        {view === 'opening' ? <OpeningBalancesView /> : period
          ? <FiscalCloseView key={period.fiscal_year} year={period.fiscal_year} initialSection="carry" embedded />
          : loading ? <SkeletonRows /> : <EmptyState title="سال مالی اختتامیه را انتخاب کنید." />}
      </TabContent>
    </>}
  </>;
}
