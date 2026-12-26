import { Chart2Icon as ChartBarIcon } from '@solar-icons/react/bold-duotone/chart-2';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';

import { EmptyState } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import type { StandardReport } from '@/lib/api/standard-reports';
import { formatDate } from '@/lib/format';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';

export function ReportTable({ report, journalPath, amountIndices = [0, 1, 2], actions }: { report: StandardReport; journalPath?: string; amountIndices?: number[]; actions?: React.ReactNode }) {
  const rows = report.sections.flatMap((section) => section.rows);
  const hasReference = rows.some((row) => row.reference || row.journal_id);
  const hasDate = rows.some((row) => row.document_date || row.interval_end_date);
  const hasStatus = rows.some((row) => row.status);
  const columnCount = 1 + amountIndices.length + Number(hasReference) + Number(hasDate) + Number(hasStatus);
  return (
    <Table stickyFirstColumn interactive={false} actions={actions} emptyContent={<EmptyState icon={<ChartBarIcon size={40} />} title="داده‌ای برای این بازه ثبت نشده است" />} caption={`${report.title} به ${unitLabel[report.basis.display_unit]}`}>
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
    <TR><TD colSpan={columnCount} className="bg-field font-medium">{section.label}</TD></TR>
    {!section.rows.length ? <TR><TD colSpan={columnCount} className="text-muted">داده‌ای در این بخش ثبت نشده است.</TD></TR> : null}
    {section.rows.map((row, index) => {
      const href = journalPath && row.journal_id
        ? `${journalPath}/${row.journal_id}${row.journal_version ? `?version=${row.journal_version}` : ''}`
        : undefined;
      return <TR key={`${row.label}:${index}`} detail={href}>
        <TD className="min-w-40">{row.label}</TD>
        {hasReference && <TD className="min-w-28">
          {href ? <Link className="inline-flex min-h-11 items-center text-primary hover:underline" href={href}><bdi>{row.reference || 'سند حسابداری'}</bdi></Link>
            : row.reference ? <bdi>{row.reference}</bdi> : '—'}
        </TD>}
        {hasDate && <TD className="whitespace-nowrap">{row.document_date ? formatDate(row.document_date) : '—'}{row.interval_end_date ? ` تا ${formatDate(row.interval_end_date)}` : ''}</TD>}
        {hasStatus && <TD className="whitespace-nowrap">{row.status ? (statusLabels[row.status] ?? row.status) : '—'}</TD>}
        {amountIndices.map((index) => {
          const amount = [row.opening_irr, row.change_irr, row.closing_irr][index];
          return <TD key={index} className="whitespace-nowrap text-end">{amount === null ? '—' : formatJournalAmount(amount, report.basis.display_unit)}</TD>;
        })}
      </TR>;
    })}
  </>;
}

const statusLabels: Record<string, string> = {
  registered: 'ثبت اولیه', outstanding: 'وصول‌نشده', presented: 'واگذار‌شده به بانک',
  cleared: 'تسویه بانکی', returned: 'برگشتی', cancelled: 'باطل‌شده',
  active: 'فعال', settled: 'تسویه‌شده', released: 'آزاد‌شده',
  current: 'سررسید‌نشده', '1_30': '۱ تا ۳۰ روز', '31_60': '۳۱ تا ۶۰ روز',
  '61_90': '۶۱ تا ۹۰ روز', over_90: 'بیش از ۹۰ روز', no_due_date: 'بدون سررسید',
};
