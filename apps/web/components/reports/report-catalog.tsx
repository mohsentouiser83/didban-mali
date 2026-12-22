'use client';

import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { EyeIcon } from '@phosphor-icons/react/dist/csr/Eye';
import { TrashIcon } from '@phosphor-icons/react/dist/csr/Trash';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { ButtonLink } from '@/components/ui/button';
import { ConfirmDialog, DialogPresence } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate, useReportRange } from '@/components/workspace/workspace-report-date';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { financialReviewOptions } from '@/lib/financial-review-catalog';
import { studioApi, type StudioSummary } from '@/lib/api/report-studio';
import { standardReportsApi } from '@/lib/api/standard-reports';
import { toPersianDigits } from '@/lib/format';

const ledgerReports = {
  'trial-balance': 'تراز آزمایشی',
  'journal-ledger': 'دفتر و گردش حساب',
  'dimension-balances': 'مانده و گردش ابعاد',
};

export function ReportCatalog() {
  const { company, can } = useCompany();
  const router = useRouter();
  const { explicit } = useReportRange();
  const asOf = useReportDate('as_of');
  const id = company.company_id;
  const base = `/companies/${id}/reports`;
  const catalog = useResource(`standard-report-catalog:${id}`, (signal) => standardReportsApi.catalog(id, signal));
  const canViewStudio = can('report_studio', 'view');
  const custom = useResource(canViewStudio ? `studio-list:${id}` : null, (signal) => studioApi.list(id, signal));
  const [deleting, setDeleting] = useState<StudioSummary>();
  const form = useFormSubmit('report-archive');
  const systemRows = Object.entries({ ...ledgerReports, ...catalog.data }).map(([key, title]) => ({
    key, title, href: `${base}/standard/${key}${explicit ? '?' + new URLSearchParams(explicit) : ''}`,
  }));
  systemRows.push(...financialReviewOptions(company.profile, can).map(({ value, label }) => ({
    key: `analysis-${value}`, title: label, href: `${base}/financial-review/${value}?as_of=${asOf}`,
  })));

  async function archive() {
    if (!deleting) return;
    const result = await form.submit(() => studioApi.archive(id, deleting.id, deleting.version));
    if (result) {
      custom.setData((custom.data ?? []).filter((row) => row.id !== deleting.id));
      setDeleting(undefined);
    }
    custom.reload();
  }

  return <>
    <PageHeader icon={<ChartBarIcon size={24} weight="duotone" />} title="گزارش‌ها" actions={canViewStudio && can('report_studio', 'create') ? <ButtonLink variant="primary" icon={<PlusIcon size={18}/>} href={`${base}/studio?create=1`}>افزودن گزارش</ButtonLink> : undefined}/>
    <Panel className="space-y-3">
      {catalog.error ? <ErrorState message={errorMessage(catalog.error)}/> : null}
      {custom.error ? <ErrorState message={errorMessage(custom.error)}/> : null}
      {catalog.loading || custom.loading && !custom.data ? <SkeletonRows/> :
        <Table caption="فهرست گزارش‌ها" stickyFirstColumn>
          <THead><tr><TH>عنوان گزارش</TH><TH type="options">نوع</TH><TH type="options">نمایش</TH><TH>نسخه</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
          <tbody>
            {systemRows.map((row) => <TR key={row.key}>
              <TD className="min-w-40 font-medium"><Link href={row.href} className="text-primary hover:underline">{row.title}</Link></TD>
              <TD value="سیستمی"><Badge>سیستمی</Badge></TD><TD>گزارش</TD><TD>—</TD>
              <TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.title}`} actions={[{ id: 'view', label: 'مشاهده', icon: <EyeIcon size={16}/>, onSelect: () => router.push(row.href) }]}/></TD>
            </TR>)}
            {(custom.data ?? []).map((row) => {
              const href = `${base}/studio?report=${row.id}&version=${row.version}`;
              return <TR key={row.id}>
                <TD className="min-w-40 font-medium"><Link href={href} className="text-primary hover:underline">{row.title}</Link></TD>
                <TD value="سفارشی"><Badge tone="primary">سفارشی</Badge></TD>
                <TD>{row.presentation === 'dashboard' ? 'داشبورد' : 'گزارش'}</TD>
                <TD>{toPersianDigits(String(row.version))}</TD>
                <TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.title}`} actions={[
                  { id: 'view', label: 'مشاهده', icon: <EyeIcon size={16}/>, onSelect: () => router.push(href) },
                  ...(row.can_delete ? [{ id: 'delete', label: 'حذف', icon: <TrashIcon size={16}/>, destructive: true, onSelect: () => { form.clearErrors(); setDeleting(row); } }] : []),
                ]}/></TD>
              </TR>;
            })}
          </tbody>
        </Table>}
    </Panel>
    <DialogPresence>{deleting && <ConfirmDialog open destructive busy={form.busy} title="حذف گزارش"
      description={`«${deleting.title}» از فهرست گزارش‌ها حذف می‌شود. سوابق و نسخه‌های ثبت‌شده حفظ می‌شوند.`}
      confirmLabel="حذف گزارش" confirmDisabled={custom.loading || !custom.data?.some((row) => row.id === deleting.id && row.version === deleting.version && row.can_delete)} error={form.formError} onCancel={() => { if (!form.busy) setDeleting(undefined); }} onConfirm={archive}/>}</DialogPresence>
  </>;
}
