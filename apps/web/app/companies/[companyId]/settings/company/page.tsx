import type { Metadata } from 'next';

import { CompanyProfileView } from '@/components/company/company-profile-view';
import { WorkspaceSectionLinks } from '@/components/workspace/workspace-section-links';
import { companyConfiguration } from '@/lib/settings-catalog';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'مشخصات شرکت' };

export default function CompanyProfilePage() {
  return (
    <RequirePermission module="company_settings" action="view">
      <WorkspaceSectionLinks label="تنظیمات شرکت" entries={companyConfiguration} />
      <CompanyProfileView />
    </RequirePermission>
  );
}
