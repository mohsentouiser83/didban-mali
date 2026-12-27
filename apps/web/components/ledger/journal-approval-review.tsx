import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableToolbarScope } from '@/components/ui/table-tools';
import type { DisplayUnit } from '@/lib/api/company';
import type { CloseEvidence } from '@/lib/api/fiscal-close';
import type { Journal, JournalLine } from '@/lib/api/journals';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, kindLabel, unitLabel } from '@/lib/journal-format';
import { AdjustmentEvidence } from './adjustment-evidence';
import { CloseChecksTable } from './fiscal-close-shared';
import { JournalTotals } from './journal-editor-view';

export function JournalApprovalReview({ approval, closeEvidence }: { approval: Journal; closeEvidence?: CloseEvidence }) {
  return (
    <div className="grid min-w-0 gap-3">
      <p>نسخهٔ {toPersianDigits(String(approval.version))} سند <bdi dir="ltr" className="wrap-anywhere">{approval.provisional_number}</bdi></p>
      <p>{formatDate(approval.document_date)} · {kindLabel[approval.kind]}</p>
      {approval.currency_code && approval.rate_irr && approval.rate_effective_date && <p className="wrap-anywhere">
        {approval.currency_code} · {formatJournalAmount(approval.rate_irr, 'IRR')} ریال · {formatDate(approval.rate_effective_date)}
        {' · '}نسخهٔ {toPersianDigits(String(approval.rate_version))} · {approval.rate_source}
      </p>}
      {approval.description && <p className="whitespace-pre-wrap wrap-anywhere">{approval.description}</p>}
      {closeEvidence && <CloseChecksTable checks={closeEvidence.controls}/>}
      {approval.adjustment && <AdjustmentEvidence evidence={approval.adjustment}/>}
      {approval.kind === 'opening' && !approval.lines.length ? <p>افتتاحیهٔ بدون مانده و بدون ردیف مالی</p> : null}
      <JournalTotals debit={approval.total_debit_irr} credit={approval.total_credit_irr} unit={approval.display_unit} />
      <JournalLinesTable lines={approval.lines} unit={approval.display_unit} caption="ردیف‌های نسخهٔ در حال تأیید" />
      {approval.replacement ? <JournalLinesTable lines={approval.replacement.lines} unit={approval.display_unit}
        caption="ردیف‌های سند جایگزین در حال تأیید" /> : null}
    </div>
  );
}

function JournalLinesTable({ lines, unit, caption }: { lines: JournalLine[]; unit: DisplayUnit; caption: string }) {
  return (
    <TableToolbarScope>
      <Table stickyFirstColumn caption={caption} searchScope="all">
        <THead><tr><TH>حساب معین</TH><TH>بدهکار ({unitLabel[unit]})</TH><TH>بستانکار ({unitLabel[unit]})</TH><TH>شرح و تخصیص</TH></tr></THead>
        <tbody>
          {lines.map((line, index) => (
            <TR key={index}>
              <TD className="min-w-36"><span>{line.account_title}</span> <bdi className="font-mono text-xs text-muted">{line.account_code}</bdi></TD>
              <TD className="text-end">{line.side === 'debit' ? formatJournalAmount(line.amount_irr, unit) : '—'}</TD>
              <TD className="text-end">{line.side === 'credit' ? formatJournalAmount(line.amount_irr, unit) : '—'}</TD>
              <TD className="min-w-32 wrap-anywhere">
                {line.amount_currency && <p><bdi>{formatJournalAmount(line.amount_currency, 'IRR')} {line.currency_code}</bdi></p>}
                <p>{line.description}</p>
                {[line.detail1_label, line.detail2_label, line.project_label, line.cost_center_label, line.sales_channel_label]
                  .filter(Boolean).map((label, labelIndex) => <p key={labelIndex} className="text-xs text-muted">{label}</p>)}
              </TD>
            </TR>
          ))}
        </tbody>
      </Table>
    </TableToolbarScope>
  );
}
