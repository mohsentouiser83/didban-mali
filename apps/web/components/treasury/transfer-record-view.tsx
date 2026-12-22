'use client';

import { SectionTabs } from '@/components/ui/section-tabs';

import { WalletIcon } from '@phosphor-icons/react/dist/csr/Wallet';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { treasuryApi, type TreasuryTransfer } from '@/lib/api/treasury';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { TransferCreateDialog } from './transfer-create-dialog';
import { TransferReversalPanel } from './transfer-reversal-panel';
import { TransferStagePanel } from './transfer-stage-panel';
import { TransferBadge } from './transfer-status';
import { DialogPresence } from '@/components/ui/dialog';

export function TransferRecordView({ transferId }: { transferId: string }) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [replacing, setReplacing] = useState(false);
  const resource = useResource(`treasury-transfer:${id}:${transferId}`, (signal) => treasuryApi.get(id, transferId, signal));
  const record = resource.data;
  const base = `/companies/${id}/treasury`;
  const transfers = useResource(record?.status === 'reversed' ? `treasury-replacements:${id}` : null,
    (signal) => treasuryApi.list(id, signal));
  const replacement = transfers.data?.find((row) => row.replaces_transfer_id === transferId);

  function updated(next: TreasuryTransfer) {
    resource.setData(next);
  }

  return <>
    <PageHeader title="جزئیات انتقال وجه" icon={<WalletIcon size={24} weight="duotone" />}
      actions={<>
        {record?.status === 'reversed' && can('treasury', 'create') && transfers.data && !replacement && !transfers.error &&
          <Button onClick={() => setReplacing(true)}>ثبت جایگزین</Button>}</>} />
    {resource.loading && !record ? <Panel><SkeletonRows /></Panel> : resource.error ? <Panel>
      <ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>} />
    </Panel> : record && <>
      <Panel className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <PanelTitle>{record.reference}{record.number && <> · <bdi dir="ltr">{record.number}</bdi></>}</PanelTitle><TransferBadge status={record.status} />
        </div>
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[['مبدأ', record.source_name || '—'], ['مقصد', record.destination_name || '—'], ['تاریخ انتقال', formatDate(record.transfer_date)],
            ['مبلغ انتقال', formatOrderAmount(record.amount_irr)]].map(([label, value]) => <div className="grid gap-1" key={label}>
            <dt className="text-sm text-muted">{label}</dt><dd className="font-medium">{value}</dd>
          </div>)}
        </dl>
        {record.replaces_transfer_id && <ButtonLink className="self-start" href={`${base}/transfers/${record.replaces_transfer_id}`}>مشاهدهٔ انتقال اصلی</ButtonLink>}
        {replacement && <ButtonLink className="self-start" href={`${base}/transfers/${replacement.id}`}>مشاهدهٔ انتقال جایگزین</ButtonLink>}
        {Boolean(transfers.error) && <ErrorState message={errorMessage(transfers.error)} action={<Button onClick={transfers.reload}>تلاش مجدد</Button>} />}
      </Panel>
      <SectionTabs label="مراحل انتقال وجه" sections={[
        {value: 'dispatch', label: 'خروج وجه', content: <TransferStagePanel key={`${record.id}:dispatch:${record.dispatch?.version ?? 'new'}`} record={record} kind="dispatch" onUpdated={updated}/>},
        {value: 'receipt', label: 'دریافت وجه', content: <TransferStagePanel key={`${record.id}:receipt:${record.receipt?.version ?? 'new'}`} record={record} kind="receipt" onUpdated={updated}/>},
        {value: 'reversal', label: 'برگشت انتقال', content: (record.status === 'received' || record.status === 'reversed') && can('journals', 'view') &&
          <TransferReversalPanel transfer={record} onUpdated={resource.reload}/>}
      ]}/>
      <DialogPresence>{replacing && <TransferCreateDialog original={record} onClose={() => setReplacing(false)}
        onCreated={(row) => { setReplacing(false); router.push(`${base}/transfers/${row.id}`); }} />}</DialogPresence>
    </>}
  </>;
}
