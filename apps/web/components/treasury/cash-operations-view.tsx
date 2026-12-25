'use client';

import { CashRegisterIcon } from '@phosphor-icons/react/dist/csr/CashRegister';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCashOperations } from '@/hooks/use-cash-operations';
import { useCompany } from '@/components/workspace/company-access-provider';
import { errorMessage } from '@/lib/api/messages';
import type { CashOperationKind } from '@/lib/api/treasury-documents';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { CashOperationCreateDialog } from './cash-operation-create-dialog';
import { documentStatusLabels, operationLabels } from './cash-operation-types';
import { DialogPresence } from '@/components/ui/dialog';

export function CashOperationsView({ kind }: { kind?: CashOperationKind }) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [creating, setCreating] = useState(false);
  const { kinds, list } = useCashOperations(kind);
  const base = `/companies/${id}/treasury/operations`;
  const canCreate = can('treasury', 'create');
  const showComparison = kinds.includes('cash_count');
  const title = kind ? operationLabels[kind] : 'عملیات بانک و صندوق';
  const createLabel = kinds.length === 1 ? `ثبت ${operationLabels[kinds[0]]}` : 'ثبت عملیات';
  if (!kinds.length) return <ErrorState message="مجوز مشاهده این عملیات را ندارید." />;

  return <>
    <PageHeader inlineActions title={title} icon={<CashRegisterIcon size={24} />} actions={
      canCreate && <Button icon={<PlusIcon size={18} />} onClick={() => setCreating(true)}>{createLabel}</Button>
    } />
    <Panel>
      {list.loading ? <SkeletonRows /> : list.error ? <ErrorState message={errorMessage(list.error)}
        action={<Button onClick={list.reload}>تلاش مجدد</Button>} /> :
        <Table stickyFirstColumn searchScope="all" caption={title}
          emptyContent={<EmptyState icon={<CashRegisterIcon size={40} />} title="عملیاتی ثبت نشده است" />}>
          <THead><tr>
            <TH>مرجع</TH><TH>تاریخ</TH><TH type="options">نوع عملیات</TH><TH>حساب یا شخص</TH>
            <TH>{kind === 'cash_count' ? 'مبلغ شمارش' : 'مبلغ'}</TH>
            {showComparison && <TH>ماندهٔ دفتر</TH>}
            {showComparison && <TH>اختلاف</TH>}
            <TH>وضعیت</TH>
          </tr></THead>
          <tbody>{list.data?.map(row => {
            const count = row.kind === 'cash_count';
            return <TR key={row.id} detail={`${base}/${row.id}`}>
              <TD><TableDataLink href={`${base}/${row.id}`}>{row.reference}</TableDataLink></TD>
              <TD>{formatDate(row.document_date)}</TD>
              <TD>{operationLabels[row.kind]}</TD>
              <TD>{row.scopeName ?? '—'}</TD>
              <TD className="whitespace-nowrap">{formatOrderAmount(row.payload.amount_irr)}</TD>
              {showComparison && <TD>{count ? comparisonAmount(row.payload.book_irr) : '—'}</TD>}
              {showComparison && <TD>{count ? comparisonAmount(row.payload.difference_irr) : '—'}</TD>}
              <TD><Badge tone={row.status === 'posted' || row.status === 'balanced' ? 'success' : row.status === 'draft' ? 'warning' : 'neutral'}>
                {documentStatusLabels[row.status]}
              </Badge></TD>
            </TR>;
          })}</tbody>
        </Table>}
    </Panel>
    <DialogPresence>
      {canCreate && creating && <CashOperationCreateDialog key={kinds.join()} kinds={kinds}
        onClose={() => setCreating(false)} onCreated={row => router.push(`${base}/${row.id}`)} />}
    </DialogPresence>
  </>;
}

function comparisonAmount(value: string | null | undefined) {
  return value == null ? 'ناموجود' : formatOrderAmount(value);
}
