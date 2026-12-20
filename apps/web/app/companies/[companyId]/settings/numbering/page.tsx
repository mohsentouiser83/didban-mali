import type { Metadata } from 'next';

import { NumberSeriesView } from '@/components/company/number-series-view';
import { WorkspaceSectionLinks } from '@/components/workspace/workspace-section-links';
import { companyConfiguration } from '@/lib/settings-catalog';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'شماره‌گذاری اسناد' };

export default function NumberSeriesPage() {
  return (
    <RequirePermission module="company_settings" action="view">
      <WorkspaceSectionLinks label="تنظیمات شرکت" entries={companyConfiguration} />
      <NumberSeriesView />
    </RequirePermission>
  );
}
