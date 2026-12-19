'use client';

import { WalletIcon, PlusIcon } from '@phosphor-icons/react';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { treasuryApi, type TransferStatus } from '@/lib/api/treasury';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { TransferCreateDialog } from './transfer-create-dialog';
import { TransferBadge, transferLabels } from './transfer-status';
import { TransitPanel } from './transit-panel';

export function TreasuryView() {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [creating, setCreating] = useState(false);
  const [status, setStatus] = useState<TransferStatus | ''>('');
  const list = useResource(`treasury-transfers:${id}`, (signal) => treasuryApi.list(id, signal));
  const records = (list.data ?? []).filter((row) => !status || row.status === status);
  const base = `/companies/${id}/treasury`;
  const createAction = can('treasury', 'create') ? <Button icon={<PlusIcon size={18} />} onClick={() => setCreating(true)}>انتقال وجه</Button> : null;

  return <>
    <PageHeader title="خزانه‌داری" icon={<WalletIcon size={24} weight="duotone" />} actions={<>{can('reports', 'view') && <ButtonLink href={`${base}/liquidity`}>نقدینگی</ButtonLink>}{can('reports', 'view') && <ButtonLink href={`${base}/activity`}>گردش حساب‌ها</ButtonLink>}<ButtonLink href={`${base}/operations`}>عملیات صندوق و تنخواه</ButtonLink><ButtonLink href={`${base}/checks`}>چک‌ها</ButtonLink><ButtonLink href={`${base}/channels`}>کانال‌های پرداخت</ButtonLink><ButtonLink href={`${base}/exchange`}>ارز و تسعیر</ButtonLink><ButtonLink href={`${base}/commitments`}>تسهیلات و ضمانت‌نامه‌ها</ButtonLink>{createAction}</>} />
    <TransitPanel transfers={list.data ?? []} />
    <Panel className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-base font-medium">انتقال بین حساب‌ها و صندوق‌ها</h2>
        <SelectField id="transfer-status" label="وضعیت انتقال" value={status}
          options={[{ value: '', label: 'همهٔ وضعیت‌ها' }, ...Object.entries(transferLabels).map(([value, label]) => ({ value, label }))]}
          onChange={(event) => setStatus(event.target.value as TransferStatus | '')} />
      </div>
      {list.loading ? <SkeletonRows /> : list.error ? <ErrorState message={errorMessage(list.error)} action={<Button onClick={list.reload}>تلاش مجدد</Button>} /> :
        !records.length ? <EmptyState icon={<WalletIcon size={32} />} title={status ? 'انتقالی مطابق فیلتر نیست' : 'انتقال وجهی ثبت نشده است'}
          action={status ? <Button variant="secondary" onClick={() => setStatus('')}>پاک کردن فیلتر</Button> : createAction} /> :
          <Table stickyFirstColumn caption="انتقال وجوه" className="[&_table]:min-w-[700px]"><THead><tr><TH>مرجع و تاریخ</TH><TH>مبدأ</TH><TH>مقصد</TH><TH>مبلغ</TH><TH>وضعیت</TH><TH>سند خروج</TH><TH>سند دریافت</TH></tr></THead>
            <tbody>{records.map((row) => <TR key={row.id}>
              <TD className="whitespace-nowrap"><ButtonLink className="justify-start px-0 text-start" variant="ghost" href={`${base}/transfers/${row.id}`}>{row.reference}</ButtonLink><p className="text-xs text-muted">{formatDate(row.transfer_date)}</p></TD>
              <TD>{row.source_name || '—'}</TD><TD>{row.destination_name || '—'}</TD><TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD>
              <TD><TransferBadge status={row.status} /></TD><TD>{row.dispatch?.journal_number ?? '—'}</TD><TD>{row.receipt?.journal_number ?? '—'}</TD>
            </TR>)}</tbody>
          </Table>}
    </Panel>
    {creating && <TransferCreateDialog onClose={() => setCreating(false)} onCreated={(row) => router.push(`${base}/transfers/${row.id}`)} />}
  </>;
}
