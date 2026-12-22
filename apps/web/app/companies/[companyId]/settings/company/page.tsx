import type { Metadata } from 'next';

import { CompanyProfileView } from '@/components/company/company-profile-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'مشخصات شرکت' };

export default function CompanyProfilePage() {
  return (
    <RequirePermission module="company_settings" action="view">
      <CompanyProfileView />
    </RequirePermission>
  );
}
