'use client';

import { WalletIcon } from '@phosphor-icons/react/dist/csr/Wallet';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { TreasuryRegisterNavigation } from '@/components/treasury/treasury-register-navigation';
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
import { TransferCreateDialog } from './transfer-create-dialog';
import { TransferBadge, transferLabels } from './transfer-status';
import { TransitPanel } from './transit-panel';
import { DialogPresence } from '@/components/ui/dialog';

export function TreasuryView() {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [creating, setCreating] = useState(false);
  const list = useResource(`treasury-transfers:${id}`, (signal) => treasuryApi.list(id, signal));
  const records = list.data ?? [];
  const base = `/companies/${id}/treasury`;
  const createAction = can('treasury', 'create') ? <Button icon={<PlusIcon size={18} />} onClick={() => setCreating(true)}>انتقال وجه</Button> : null;

  return <>
    <PageHeader title="انتقال وجوه" icon={<WalletIcon size={24} weight="duotone" />} actions={createAction} />
    <TreasuryRegisterNavigation current={'transfers'} />
    <TransitPanel transfers={list.data ?? []} />
    <Panel className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-base font-medium">انتقال بین حساب‌ها و صندوق‌ها</h2>
      </div>
      {list.loading ? <SkeletonRows /> : list.error ? <ErrorState message={errorMessage(list.error)} action={<Button onClick={list.reload}>تلاش مجدد</Button>} /> :
        <Table stickyFirstColumn searchScope="all" caption="انتقال وجوه" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<WalletIcon size={40} weight="duotone" />} title="انتقال وجهی ثبت نشده است" action={createAction} />}><THead><tr><TH>مرجع و تاریخ</TH><TH>مبدأ</TH><TH>مقصد</TH><TH>مبلغ</TH><TH>وضعیت</TH><TH>سند خروج</TH><TH>سند دریافت</TH></tr></THead>
            <tbody>{records.length ? records.map((row) => <TR key={row.id}>
              <TD className="whitespace-nowrap"><TableDataLink className="justify-start px-0 text-start" href={`${base}/transfers/${row.id}`}>{row.reference}</TableDataLink><p className="text-xs text-muted">{formatDate(row.transfer_date)}</p></TD>
              <TD>{row.source_name || '—'}</TD><TD>{row.destination_name || '—'}</TD><TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD>
              <TD value={transferLabels[row.status]}><TransferBadge status={row.status} /></TD><TD>{row.dispatch?.journal_number ?? '—'}</TD><TD>{row.receipt?.journal_number ?? '—'}</TD>
            </TR>) : null}</tbody>
          </Table>}
    </Panel>
    <DialogPresence>{creating && <TransferCreateDialog onClose={() => setCreating(false)} onCreated={(row) => router.push(`${base}/transfers/${row.id}`)} />}</DialogPresence>
  </>;
}
