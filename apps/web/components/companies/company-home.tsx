'use client';

import { HouseIcon } from '@phosphor-icons/react/dist/csr/House';

import { DefaultDashboard } from '@/components/reports/default-dashboard';
import { ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { useCompany } from '@/components/workspace/company-access-provider';

export function CompanyHome() {
  const { company, can } = useCompany();
  const base = `/companies/${company.company_id}`;
  return (
    <>
      <PageHeader icon={<HouseIcon size={24} weight="duotone" />} title="میز کار" description={company.name}
        actions={can('reports', 'view') ? <>
          <ButtonLink href={`${base}/finance-work?mine=true`}>صف کار‌های مالی</ButtonLink>
          <ButtonLink href={`${base}/reports/financial-review`}>تحلیل مالی</ButtonLink>
        </> : undefined} />
      <DefaultDashboard />
    </>
  );
}
