'use client';

import { UserCircleIcon } from '@solar-icons/react/bold-duotone/user-circle';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { branchScopeLabels } from '@/lib/access-labels';
import { errorMessage } from '@/lib/api/messages';

export default function MyAccessPage() {
  const { access, loading, error, reload } = useCompany();
  return <>
    <PageHeader icon={<UserCircleIcon size={24} />} title="دسترسی من" />
    <Panel>
      {loading && !access ? <SkeletonRows rows={2} /> : !access ? <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} /> : (
        <dl className="grid gap-4 sm:grid-cols-2">
          <div><dt className="text-sm text-muted">دسترسی‌ها</dt><dd className="font-medium">{access.membership_id ? access.profile_names.join('، ') || 'بدون دسترسی' : 'مدیر نصب (بدون عضویت)'}</dd></div>
          <div><dt className="text-sm text-muted">دامنهٔ شعبه</dt><dd className="font-medium">{branchScopeLabels[access.branch_scope]}</dd></div>
        </dl>
      )}
    </Panel>
  </>;
}
