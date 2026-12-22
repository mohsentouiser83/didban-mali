
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { amountKeys, type StudioDimension } from '@/lib/api/report-studio';
import type { StandardReport } from '@/lib/api/standard-reports';
import { formatDate } from '@/lib/format';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';

type Section = StandardReport['sections'][number];

export function StudioPivot({ section, columns, amountIndices, unit, groupBy, pivotBy, onEvidence, actions }: {
  section: Section; columns: StandardReport['columns']; amountIndices: number[]; unit: StandardReport['basis']['display_unit'];
  groupBy: StudioDimension | null; pivotBy: StudioDimension | null;
  actions?: React.ReactNode;
  onEvidence?: (group: string, pivot?: string) => void;
}) {
  const groups = [...new Set(section.rows.map((row) => row.label))];
  const pivots = [...new Set(section.rows.map((row) => row.reference))];
  const rows = new Map(section.rows.map((row) => [JSON.stringify([row.label, row.reference]), row]));
  return <Table stickyFirstColumn actions={actions} searchScope="all" caption={`${section.label} به ${unitLabel[unit]}`}>
    <THead><tr><TH>گروه</TH>{pivots.flatMap((pivot) => amountIndices.map((index) => <TH key={JSON.stringify([pivot, index])} className="text-end">{dimensionLabel(pivot, pivotBy)} · {columns[index]}</TH>))}</tr></THead>
    <tbody>{groups.map((group) => <TR key={group}>
      <TD className="min-w-32">{dimensionLabel(group, groupBy)}</TD>
      {pivots.flatMap((pivot) => amountIndices.map((index) => {
        const row = rows.get(JSON.stringify([group, pivot]));
        const amount = row?.[amountKeys[index]];
        return <TD key={JSON.stringify([pivot, index])} className="whitespace-nowrap text-end">
          {amount == null ? '—' : onEvidence && pivot !== null ? <TableDataButton aria-label={`شواهد ${dimensionLabel(group, groupBy)}، ${dimensionLabel(pivot, pivotBy)}، ${columns[index]}، ${formatJournalAmount(amount, unit)}`} onClick={() => onEvidence(group, pivot)}>{formatJournalAmount(amount, unit)}</TableDataButton> : formatJournalAmount(amount, unit)}
        </TD>;
      }))}
    </TR>)}</tbody>
  </Table>;
}

export function dimensionLabel(value: string | null, dimension: StudioDimension | null) {
  if (value === null) return 'نامشخص';
  return dimension === 'document_date' && /^\d{4}-\d{2}-\d{2}$/.test(value) ? formatDate(value) : value;
}
