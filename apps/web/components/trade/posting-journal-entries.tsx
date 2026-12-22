import { PanelTitle } from '@/components/ui/panel';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import type { TradePostingJournal } from '@/lib/api/trade-documents';
import { formatOrderAmount } from '@/lib/trade-orders';

export function PostingJournalEntries({ entries, caption, actions }: { entries: TradePostingJournal['entries']; caption: string; actions?: React.ReactNode }) {
  return (
    <>
      <PanelTitle>ردیف‌های سند حسابداری</PanelTitle>
      <Table caption={caption} actions={actions} searchScope="all">
        <THead><tr><TH>حساب معین</TH><TH className="text-end">بدهکار</TH><TH className="text-end">بستانکار</TH></tr></THead>
        <tbody>
          {entries.map((entry, index) => (
            <TR key={index}>
              <TD className="min-w-32"><bdi dir="ltr" className="font-mono text-xs text-muted">{entry.account_code}</bdi> {entry.account_title}</TD>
              <TD className="whitespace-nowrap text-end">{entry.side === 'debit' ? formatOrderAmount(entry.amount_irr) : '—'}</TD>
              <TD className="whitespace-nowrap text-end">{entry.side === 'credit' ? formatOrderAmount(entry.amount_irr) : '—'}</TD>
            </TR>
          ))}
        </tbody>
      </Table>
    </>
  );
}
