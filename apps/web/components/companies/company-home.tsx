'use client';

import { HouseIcon } from '@phosphor-icons/react/dist/csr/House';

import { DefaultDashboard } from '@/components/reports/default-dashboard';
import { PageHeader } from '@/components/ui/page-header';
import { useCompany } from '@/components/workspace/company-access-provider';

export function CompanyHome() {
  const { company } = useCompany();
  return (
    <>
      <PageHeader icon={<HouseIcon size={24} weight="duotone" />} title="میز کار" description={company.name} />
      <DefaultDashboard />
    </>
  );
}
