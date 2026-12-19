import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import type { TreasuryStage } from '@/lib/api/treasury';
import { formatOrderAmount } from '@/lib/trade-orders';

export function DocumentEntries({ entries }: { entries: TreasuryStage['entries'] }) {
  return <Table caption="آرتیکل‌های سند"><THead><tr><TH>حساب</TH><TH>طرف</TH><TH>مبلغ</TH></tr></THead>
    <tbody>{entries.map((entry, index) => <TR key={index}><TD>{entry.account_code} · {entry.account_title}</TD>
      <TD>{entry.side === 'debit' ? 'بدهکار' : 'بستانکار'}</TD><TD className="whitespace-nowrap">{formatOrderAmount(entry.amount_irr)}</TD></TR>)}</tbody>
  </Table>;
}
