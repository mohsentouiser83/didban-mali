'use client';

import { WalletIcon } from '@phosphor-icons/react/dist/csr/Wallet';
import { Button } from '@/components/ui/button';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { treasuryApi } from '@/lib/api/treasury';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { TransferBadge, transferLabels } from './transfer-status';

export function TransferRegister() {
  const { company: { company_id: id } } = useCompany();
  const list = useResource(`treasury-transfers:${id}`, (signal) => treasuryApi.list(id, signal));
  const records = list.data ?? [];
  const base = `/companies/${id}/treasury`;

  return <Panel>
    {list.loading ? <SkeletonRows /> : list.error ? <ErrorState message={errorMessage(list.error)} action={<Button onClick={list.reload}>تلاش مجدد</Button>} /> :
      <Table stickyFirstColumn searchScope="all" caption="انتقال وجوه" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<WalletIcon size={40} />} title="انتقال وجهی ثبت نشده است" />}>
        <THead><tr><TH>مرجع و تاریخ</TH><TH>مبدأ</TH><TH>مقصد</TH><TH>مبلغ</TH><TH>کارمزد بانکی</TH><TH type="options">وضعیت</TH><TH>سند خروج</TH><TH>سند دریافت</TH></tr></THead>
          <tbody>{records.length ? records.map((row) => <TR key={row.id} detail={`${base}/transfers/${row.id}`}>
            <TD className="whitespace-nowrap"><TableDataLink className="justify-start px-0 text-start" href={`${base}/transfers/${row.id}`}>{row.reference}</TableDataLink><p className="text-xs text-muted">{formatDate(row.transfer_date)}</p></TD>
            <TD>{row.source_name || '—'}</TD><TD>{row.destination_name || '—'}</TD><TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD>
            <TD>{row.bank_fee_irr ? formatOrderAmount(row.bank_fee_irr) : '—'}</TD>
            <TD value={transferLabels[row.status]}><TransferBadge status={row.status} /></TD><TD>{row.dispatch?.journal_number ?? '—'}</TD><TD>{row.receipt?.journal_number ?? '—'}</TD>
          </TR>) : null}</tbody>
        </Table>}
  </Panel>;
}
