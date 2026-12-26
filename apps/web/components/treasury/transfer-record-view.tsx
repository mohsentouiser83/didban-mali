'use client';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { SectionTabs } from '@/components/ui/section-tabs';

import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { treasuryApi, type TreasuryTransfer } from '@/lib/api/treasury';
import { formatDate } from '@/lib/format';
import { bankDetails, TreasuryRecord } from './treasury-summary';
import { useTreasuryBranchName } from './credit-controls';
import { TransferEntry } from './transfer-entry';
import { TransferReversalPanel } from './transfer-reversal-panel';
import { TransferStagePanel } from './transfer-stage-panel';
import { TransferBadge } from './transfer-status';

export function TransferRecordView({ transferId }: { transferId: string }) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [replacing, setReplacing] = useState(false);
  const resource = useResource(`treasury-transfer:${id}:${transferId}`, (signal) => treasuryApi.get(id, transferId, signal));
  const record = resource.data;
  const branchName = useTreasuryBranchName(record?.branch_id ?? null);
  const base = `/companies/${id}/treasury`;
  const transfers = useResource(record?.status === 'reversed' ? `treasury-replacements:${id}` : null,
    (signal) => treasuryApi.list(id, signal));
  const replacement = transfers.data?.find((row) => row.replaces_transfer_id === transferId);

  function updated(next: TreasuryTransfer) {
    resource.setData(next);
  }

  if (record && replacing && can('treasury_transfers', 'create')) return <TransferEntry original={record}
    onClose={() => setReplacing(false)} onCreated={row => { setReplacing(false); router.push(`${base}/transfers/${row.id}`); }} />;
  return <>
    <PageHeader title="جزئیات انتقال وجه" icon={<WalletIcon size={24} />} />
    {resource.loading && !record ? <Panel><SkeletonRows /></Panel> : resource.error ? <Panel>
      <ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>} />
    </Panel> : record && <>
      <TreasuryRecord label="مبلغ انتقال" amount={record.amount_irr}
        details={bankDetails(record.amount_irr, record.bank_fee_irr, 'transfer')}
        fields={[
          ['تاریخ انتقال', formatDate(record.transfer_date), 'date'],
          ['شعبه', branchName, 'branch'],
          ['مرجع انتقال', record.reference, 'reference'],
          ['وضعیت', <TransferBadge key="status" status={record.status} />, 'status'],
          ['مبدأ', record.source_name || '—', 'source'],
          ['مقصد', record.destination_name || '—', 'destination'],
          ...(record.number ? [['شماره سند', record.number, 'reference'] as const] : []),
        ]}>
        <DetailActions>
          {record.bank_fee_document_id && can('treasury_documents', 'view') && <ButtonLink variant="soft" icon={detailIcon('evidence')}
            href={`${base}/operations/${record.bank_fee_document_id}`}>سند کارمزد بانکی</ButtonLink>}
          {record?.status === 'reversed' && can('treasury_transfers', 'create') && transfers.data && !replacement && !transfers.error &&
            <Button icon={detailIcon('add')} onClick={() => setReplacing(true)}>ثبت جایگزین</Button>}
          {record.replaces_transfer_id && <ButtonLink variant="soft" icon={detailIcon('link')} href={`${base}/transfers/${record.replaces_transfer_id}`}>مشاهدهٔ انتقال اصلی</ButtonLink>}
          {replacement && <ButtonLink variant="soft" icon={detailIcon('link')} href={`${base}/transfers/${replacement.id}`}>مشاهدهٔ انتقال جایگزین</ButtonLink>}
        </DetailActions>
        {Boolean(transfers.error) && <ErrorState message={errorMessage(transfers.error)} action={<Button onClick={transfers.reload}>تلاش مجدد</Button>} />}
      </TreasuryRecord>
      <SectionTabs label="مراحل انتقال وجه" initialValue={record.status === 'reversed' ? 'reversal' : record.dispatch?.status === 'posted' ? 'receipt' : 'dispatch'} sections={[
        {value: 'dispatch', label: 'خروج وجه', content: <TransferStagePanel key={`${record.id}:dispatch:${record.dispatch?.version ?? 'new'}`} record={record} kind="dispatch" onUpdated={updated}/>},
        {value: 'receipt', label: 'دریافت وجه', content: <TransferStagePanel key={`${record.id}:receipt:${record.receipt?.version ?? 'new'}`} record={record} kind="receipt" onUpdated={updated}/>},
        {value: 'reversal', label: 'برگشت انتقال', content: (record.status === 'received' || record.status === 'reversed') && can('journals', 'view') &&
          <TransferReversalPanel transfer={record} onUpdated={resource.reload}/>}
      ]}/>
    </>}
  </>;
}
