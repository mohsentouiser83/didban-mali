import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';
import Link from 'next/link';

import { TableDownloadMenu } from '@/components/ui/workbook-export-link';
import { Button } from '@/components/ui/button';
import { FormMessage } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { standardReportsApi, type StandardReport } from '@/lib/api/standard-reports';
import { formatDate, formatDateTime, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';

export function StandardReportPanel({ kind, query }: { kind: string; query: string | null }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const report = useResource(query ? `standard-report:${id}:${kind}:${query}` : null,
    (signal) => standardReportsApi.read(id, kind, query!, signal));
  const data = report.data;
  const canExport = can('reports', 'export') && (kind !== 'payroll' || can('payroll', 'export'));

  return (
    <Panel className="flex flex-col gap-4" aria-label="نتیجهٔ گزارش" aria-busy={report.loading}>
      {report.loading && !data ? <SkeletonRows /> : report.error && !data ? (
        <ErrorState message={errorMessage(report.error)} action={<Button variant="secondary" onClick={report.reload}>تلاش مجدد</Button>} />
      ) : !data || !query ? (
        <EmptyState icon={<ChartBarIcon size={40} weight="duotone" />} title="بازهٔ گزارش را مشخص کنید" />
      ) : (
        <>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 space-y-1">
              <h2 className="text-xl font-medium">{data.title}</h2>
              <p className="text-sm text-muted">{formatDate(data.basis.start_date)} تا {formatDate(data.basis.end_date)} · {unitLabel[data.basis.display_unit]}</p>
              <p className="text-xs text-muted">نسخهٔ تنظیمات {toPersianDigits(String(data.basis.settings_version))} · تولید‌شدهٔ سامانه</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" busy={report.loading} onClick={report.reload}>به‌روزرسانی</Button>
            </div>
          </div>
          {report.loading ? <FormMessage tone="warning">در حال به‌روزرسانی؛ نتیجهٔ قبلی نمایش داده می‌شود.</FormMessage> : null}
          {report.error ? <FormMessage tone="warning">{errorMessage(report.error)} نتیجهٔ قبلی نمایش داده می‌شود.</FormMessage> : null}
          {data.coverage.map(({ code, description }) => <FormMessage key={code} tone="warning">{description}</FormMessage>)}
          <ReportTable report={data} journalPath={can('journals', 'view') ? `/companies/${id}/journals` : undefined}
            actions={canExport && !report.loading && !report.error && <TableDownloadMenu options={(['xlsx','pdf','csv'] as const).map(format => ({ format, href: standardReportsApi.exportUrl(id, kind, query, data.source_version, format) }))} label="گزارش"/>} />
          <dl className="grid gap-1 text-xs text-muted">
            <div className="flex flex-wrap gap-1"><dt>زمان تهیه</dt><dd>{formatDateTime(data.basis.calculated_at)}</dd></div>
            <div className="flex flex-wrap gap-1"><dt>نسخهٔ سیاست</dt><dd><bdi>{data.policy_version}</bdi></dd></div>
            <div className="min-w-0"><dt>نسخهٔ منبع</dt><dd className="wrap-anywhere"><bdi>{data.source_version}</bdi></dd></div>
          </dl>
        </>
      )}
    </Panel>
  );
}

export function ReportTable({ report, journalPath, amountIndices = [0, 1, 2], actions }: { report: StandardReport; journalPath?: string; amountIndices?: number[]; actions?: React.ReactNode }) {
  const rows = report.sections.flatMap((section) => section.rows);
  const hasReference = rows.some((row) => row.reference || row.journal_id);
  const hasDate = rows.some((row) => row.document_date || row.interval_end_date);
  const hasStatus = rows.some((row) => row.status);
  const columnCount = 1 + amountIndices.length + Number(hasReference) + Number(hasDate) + Number(hasStatus);
  return (
    <Table stickyFirstColumn interactive={false} actions={actions} emptyContent={<EmptyState icon={<ChartBarIcon size={40} weight="duotone" />} title="داده‌ای برای این بازه ثبت نشده است" />} caption={`${report.title} به ${unitLabel[report.basis.display_unit]}`}>
      <THead><tr><TH>شرح</TH>{hasReference && <TH>مرجع</TH>}{hasDate && <TH>تاریخ</TH>}{hasStatus && <TH>وضعیت</TH>}
        {amountIndices.map((index) => <TH key={index} className="text-end">{report.columns[index]}</TH>)}</tr></THead>
      <tbody>{rows.length > 0 && report.sections.map((section, sectionIndex) => (
        <ReportSection key={`${section.label}:${sectionIndex}`} section={section} report={report} journalPath={journalPath}
          hasReference={hasReference} hasDate={hasDate} hasStatus={hasStatus} columnCount={columnCount} amountIndices={amountIndices} />
      ))}</tbody>
    </Table>
  );
}

function ReportSection({ section, report, journalPath, hasReference, hasDate, hasStatus, columnCount, amountIndices }: {
  section: StandardReport['sections'][number]; report: StandardReport; journalPath?: string;
  hasReference: boolean; hasDate: boolean; hasStatus: boolean; columnCount: number; amountIndices: number[];
}) {
  return <>
    <TR><TD colSpan={columnCount} className="bg-canvas font-medium">{section.label}</TD></TR>
    {!section.rows.length ? <TR><TD colSpan={columnCount} className="text-muted">داده‌ای در این بخش ثبت نشده است.</TD></TR> : null}
    {section.rows.map((row, index) => (
      <TR key={`${row.label}:${index}`}>
        <TD className="min-w-40">{row.label}</TD>
        {hasReference && <TD className="min-w-28">
          {journalPath && row.journal_id ? <Link className="inline-flex min-h-11 items-center text-primary hover:underline" href={`${journalPath}/${row.journal_id}${row.journal_version ? `?version=${row.journal_version}` : ''}`}><bdi>{row.reference || 'سند حسابداری'}</bdi></Link>
            : row.reference ? <bdi>{row.reference}</bdi> : '—'}
        </TD>}
        {hasDate && <TD className="whitespace-nowrap">{row.document_date ? formatDate(row.document_date) : '—'}{row.interval_end_date ? ` تا ${formatDate(row.interval_end_date)}` : ''}</TD>}
        {hasStatus && <TD className="whitespace-nowrap">{row.status ? (statusLabels[row.status] ?? row.status) : '—'}</TD>}
        {amountIndices.map((index) => {
          const amount = [row.opening_irr, row.change_irr, row.closing_irr][index];
          return <TD key={index} className="whitespace-nowrap text-end">{amount === null ? '—' : formatJournalAmount(amount, report.basis.display_unit)}</TD>;
        })}
      </TR>
    ))}
  </>;
}

const statusLabels: Record<string, string> = {
  registered: 'ثبت اولیه', outstanding: 'وصول‌نشده', presented: 'واگذار‌شده به بانک',
  cleared: 'تسویه بانکی', returned: 'برگشتی', cancelled: 'باطل‌شده',
  active: 'فعال', settled: 'تسویه‌شده', released: 'آزاد‌شده',
  current: 'سررسید‌نشده', '1_30': '۱ تا ۳۰ روز', '31_60': '۳۱ تا ۶۰ روز',
  '61_90': '۶۱ تا ۹۰ روز', over_90: 'بیش از ۹۰ روز', no_due_date: 'بدون سررسید',
};
