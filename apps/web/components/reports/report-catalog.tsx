'use client';

import { Chart2Icon as ChartBarIcon } from '@solar-icons/react/bold-duotone/chart-2';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { EyeIcon } from '@solar-icons/react/linear/eye';
import { TrashBinTrashIcon as TrashIcon } from '@solar-icons/react/linear/trash-bin-trash';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState } from 'react';

import { ButtonLink } from '@/components/ui/button';
import { ConfirmDialog, DialogPresence } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { archiveReport, reportArchiveBatch } from './report-archive';
import { reportStatistics } from './report-statistics';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { studioApi, type StudioSummary } from '@/lib/api/report-studio';
import { toPersianDigits } from '@/lib/format';

export function ReportCatalog() {
  const { company, can } = useCompany();
  const router = useRouter();
  const id = company.company_id;
  const base = `/companies/${id}/reports`;
  const canViewStudio = can('report_studio', 'view');
  const custom = useResource(canViewStudio ? `studio-list:${id}` : null, (signal) => studioApi.list(id, signal));
  const [deleting, setDeleting] = useState<StudioSummary>();
  const form = useFormSubmit('report-archive');

  async function archive() {
    if (!deleting) return;
    const result = await form.submit(() => archiveReport(id, deleting));
    if (result) {
      custom.setData((custom.data ?? []).filter((row) => row.id !== deleting.id));
      setDeleting(undefined);
    }
    custom.reload();
  }

  return <>
    <PageHeader icon={<ChartBarIcon size={24} />} title="گزارش‌ها" actions={canViewStudio && can('report_studio', 'create') ? <ButtonLink variant="primary" icon={<PlusIcon size={18}/>} href={`${base}/studio?create=1`}>افزودن گزارش</ButtonLink> : undefined}/>
    <Panel className="space-y-3">
      {custom.error ? <ErrorState message={errorMessage(custom.error)}/> : null}
      {custom.loading && !custom.data ? <SkeletonRows/> : custom.error && !custom.data ? null :
        <Table caption="فهرست گزارش‌ها" stickyFirstColumn onBatchComplete={custom.reload}
          statistics={{ ...reportStatistics, loading: custom.loading, error: custom.error }}>
          <THead><tr><TH>عنوان گزارش</TH><TH type="options">نمایش</TH><TH>نسخه</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
          <tbody>
            {(custom.data ?? []).map((row) => {
              const href = `${base}/studio?report=${row.id}&version=${row.version}`;
              return <TR key={row.id} batch={!custom.error ? reportArchiveBatch(id, row) : undefined} statistics={{ groups: [row.presentation, row.mode] }} detail={href}>
                <TD className="min-w-40 font-medium"><Link href={href} className="text-primary hover:underline">{row.title}</Link></TD>
                <TD>{row.presentation === 'dashboard' ? 'داشبورد' : 'گزارش'}</TD>
                <TD>{toPersianDigits(String(row.version))}</TD>
                <TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.title}`} actions={[
                  { id: 'view', label: 'مشاهده', icon: <EyeIcon size={16}/>, onSelect: () => router.push(href) },
                  ...(row.can_edit ? [{ id: 'dashboard', label: row.presentation === 'dashboard' ? 'تنظیمات داشبورد' : 'تنظیم به‌عنوان داشبورد', icon: <ChartBarIcon size={16}/>, onSelect: () => router.push(`${href}&dashboard=1`) }] : []),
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
