'use client';

import { HomeAngleIcon as HouseIcon } from '@solar-icons/react/bold-duotone/home-angle';

import { DefaultDashboard } from '@/components/reports/default-dashboard';
import { PageHeader } from '@/components/ui/page-header';
import { useCompany } from '@/components/workspace/company-access-provider';

export function CompanyHome() {
  const { company } = useCompany();
  return (
    <>
      <PageHeader icon={<HouseIcon size={24} />} title="میز کار" description={company.name} />
      <DefaultDashboard />
    </>
  );
}
