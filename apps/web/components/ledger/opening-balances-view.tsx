'use client';

import { NotebookIcon } from '@phosphor-icons/react/dist/csr/Notebook';

import { JournalEditorView } from '@/components/ledger/journal-editor-view';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { errorMessage } from '@/lib/api/messages';

export function OpeningBalancesView() {
  const { company, can } = useCompany();
  const { period, loading, error, reload } = useCompanyPeriod();
  if (loading) return <Panel><SkeletonRows rows={5} /></Panel>;
  if (period) return <JournalEditorView key={period.fiscal_year} openingPeriod={period} />;
  return <>
    <PageHeader icon={<NotebookIcon size={24} weight="duotone" />} title="مانده‌های افتتاحیه اولیه" />
    <Panel>{error ? <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} /> :
      <EmptyState title={can('periods', 'view') ? 'ابتدا دورهٔ مالی افتتاحیه را تعریف یا انتخاب کنید.' : 'برای انتخاب دورهٔ مالی به مجوز مشاهدهٔ دوره‌ها نیاز دارید.'}
        action={can('periods', 'view') ? <ButtonLink href={`/companies/${company.company_id}/settings/periods`}>دوره‌های مالی</ButtonLink> : undefined} />}
    </Panel>
  </>;
}
