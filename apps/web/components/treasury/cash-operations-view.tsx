'use client';

import { CalculatorIcon } from '@solar-icons/react/line-duotone/calculator';
import { CashOutIcon as CashRegisterIcon } from '@solar-icons/react/line-duotone/cash-out';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCashCounts } from '@/hooks/use-cash-operations';
import { useCompany } from '@/components/workspace/company-access-provider';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { CashOperationCreateDialog } from './cash-operation-create-dialog';
import { documentStatusLabels, operationLabels } from './cash-operation-types';
import { DialogPresence } from '@/components/ui/dialog';

export function CashOperationsView() {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [creating, setCreating] = useState(false);
  const { allowed, list } = useCashCounts();
  const base = `/companies/${id}/treasury/operations`;
  const canCreate = can('treasury', 'create');
  const title = operationLabels.cash_count;
  if (!allowed) return <ErrorState message="مجوز مشاهدهٔ شمارش صندوق را ندارید." />;

  return <>
    <PageHeader inlineActions title={title} icon={<CashRegisterIcon size={24} />} actions={
      canCreate && <Button icon={<PlusIcon size={18} />} onClick={() => setCreating(true)}>ثبت شمارش صندوق</Button>
    } />
    <Panel>
      {list.loading ? <SkeletonRows /> : list.error ? <ErrorState message={errorMessage(list.error)}
        action={<Button onClick={list.reload}>تلاش مجدد</Button>} /> :
        <Table stickyFirstColumn searchScope="all" caption={title}
          statistics={{ metrics: [
            { label: 'تعداد شمارش‌ها', kind: 'count', icon: CalculatorIcon },
            { label: 'صندوق‌های متمایز', kind: 'distinct', icon: CashRegisterIcon, by: 'cashbox' },
            { label: 'بدون اختلاف', kind: 'count', icon: CheckCircleIcon, group: 'balanced' },
            { label: 'پیش‌نویس', kind: 'count', icon: PencilSimpleIcon, group: 'draft' },
          ] }}
          emptyContent={<EmptyState icon={<CashRegisterIcon size={40} />} title="شمارشی ثبت نشده است" />}>
          <THead><tr>
            <TH>مرجع</TH><TH>تاریخ</TH><TH>صندوق</TH><TH>مبلغ شمارش</TH>
            <TH>ماندهٔ دفتر</TH><TH>اختلاف</TH>
            <TH>وضعیت</TH>
          </tr></THead>
          <tbody>{list.data?.map(row => {
            return <TR key={row.id} statistics={{ groups: [row.status], ids: { cashbox: row.scope_id } }} detail={`${base}/${row.id}`}>
              <TD><TableDataLink href={`${base}/${row.id}`}>{row.reference}</TableDataLink></TD>
              <TD>{formatDate(row.document_date)}</TD>
              <TD>{row.scopeName ?? '—'}</TD>
              <TD className="whitespace-nowrap">{formatOrderAmount(row.payload.amount_irr)}</TD>
              <TD>{comparisonAmount(row.payload.book_irr)}</TD>
              <TD>{comparisonAmount(row.payload.difference_irr)}</TD>
              <TD value={documentStatusLabels[row.status]}><Badge tone={row.status === 'posted' || row.status === 'balanced' ? 'success' : row.status === 'draft' ? 'warning' : 'neutral'}>
                {documentStatusLabels[row.status]}
              </Badge></TD>
            </TR>;
          })}</tbody>
        </Table>}
    </Panel>
    <DialogPresence>
      {canCreate && creating && <CashOperationCreateDialog
        onClose={() => setCreating(false)} onCreated={row => router.push(`${base}/${row.id}`)} />}
    </DialogPresence>
  </>;
}

function comparisonAmount(value: string | null | undefined) {
  return value == null ? 'ناموجود' : formatOrderAmount(value);
}
