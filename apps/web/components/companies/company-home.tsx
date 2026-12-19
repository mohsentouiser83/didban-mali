'use client';

import { CaretLeftIcon, HouseIcon } from '@phosphor-icons/react';
import Link from 'next/link';

import { DefaultDashboard } from '@/components/reports/default-dashboard';
import { ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { branchScopeLabels, roleLabels } from '@/lib/access-labels';
import { settingsEntries, settingsHref, settingsEntryAllowed } from '@/lib/settings-catalog';

// Company home: the caller's own access and the setup areas they may open.
export function CompanyHome() {
  const { company, access, can } = useCompany();
  const entries = settingsEntries.filter((entry) => entry.category !== 'connections' && settingsEntryAllowed(entry,can,access?.branch_scope));

  return (
    <>
      <PageHeader icon={<HouseIcon size={24} weight="duotone" />} title="میز کار" description={company.name} actions={can('reports', 'view') ? <><ButtonLink href={`/companies/${company.company_id}/finance-work?mine=true`}>صف کارهای مالی</ButtonLink><ButtonLink href={`/companies/${company.company_id}/reports/financial-review`}>تحلیل مالی</ButtonLink></> : undefined} />
      <DefaultDashboard />
      <Panel aria-labelledby="my-access-title">
        <PanelTitle id="my-access-title">دسترسی من در این شرکت</PanelTitle>
        {access ? (
          <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs text-muted">نقش</dt>
              <dd className="font-medium">{access.role ? roleLabels[access.role] : 'مدیر نصب (بدون عضویت)'}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted">دامنهٔ شعبه</dt>
              <dd className="font-medium">{branchScopeLabels[access.branch_scope]}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted">مجوزهای مؤثر</dt>
              <dd className="font-medium tabular-nums">{access.permissions.length.toLocaleString('fa-IR')}</dd>
            </div>
          </dl>
        ) : (
          <div className="mt-3">
            <SkeletonRows rows={1} />
          </div>
        )}
      </Panel>
      {entries.length ? (
        <Panel aria-labelledby="setup-title">
          <PanelTitle id="setup-title">راهاندازی شرکت</PanelTitle>
          <ul className="mt-3 grid gap-2 md:grid-cols-3">
            {entries.map((entry) => (
              <li key={entry.id}>
                <Link
                  href={settingsHref(company.company_id, entry)}
                  className="flex min-h-16 items-center justify-between gap-3 rounded-control border border-border px-4 py-3 transition-colors duration-(--duration-control) hover:border-lilac hover:bg-lilac-soft"
                >
                  <span className="min-w-0">
                    <span className="block font-medium">{entry.label}</span>
                    <span className="block text-xs text-muted">{entry.description}</span>
                  </span>
                  <CaretLeftIcon aria-hidden size={16} className="shrink-0 text-muted" />
                </Link>
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
    </>
  );
}
