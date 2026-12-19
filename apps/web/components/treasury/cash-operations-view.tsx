'use client';

import { CashRegisterIcon, PlusIcon } from '@phosphor-icons/react';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { treasuryDocumentsApi, type CashOperationKind } from '@/lib/api/treasury-documents';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { CashOperationCreateDialog } from './cash-operation-create-dialog';
import { documentStatusLabels, operationLabels } from './cash-operation-types';

export function CashOperationsView() {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [kind, setKind] = useState<CashOperationKind>('cash_count');
  const [creating, setCreating] = useState(false);
  const scopeKind = kind === 'cash_count' ? 'cash_box' : kind === 'bank_fee' ? 'bank_account' : 'employee';
  const scopeModule = scopeKind === 'cash_box' ? 'cashboxes' : scopeKind === 'bank_account' ? 'bank_accounts' : 'payroll';
  const list = useResource(`cash-operations:${id}:${kind}`, (signal) => treasuryDocumentsApi.list(id, kind, signal));
  const scopes = useResource(can(scopeModule, 'view') ? `treasury-scope:${id}:${scopeKind}` : null,
    (signal) => masterApi.list(id, scopeKind, signal));
  const base = `/companies/${id}/treasury`;
  const createAction = can('treasury', 'create') && can(scopeModule, 'view')
    ? <Button icon={<PlusIcon size={18} />} onClick={() => setCreating(true)}>ثبت {operationLabels[kind]}</Button> : null;

  return <>
    <PageHeader title="عملیات صندوق و تنخواه" icon={<CashRegisterIcon size={24} />} actions={<>
      <ButtonLink href={base}>خزانه‌داری</ButtonLink>{createAction}
    </>} />
    <Panel className="grid gap-4">
      <SelectField id="cash-operation-kind" label="نوع عملیات" value={kind}
        options={Object.entries(operationLabels).filter(([value]) => !value.startsWith('petty_') || can('payroll', 'view')).map(([value, label]) => ({ value, label }))}
        onChange={(event) => setKind(event.target.value as CashOperationKind)} />
      {list.loading ? <SkeletonRows /> : list.error ? <ErrorState message={errorMessage(list.error)} action={<Button onClick={list.reload}>تلاش مجدد</Button>} /> :
        !list.data?.length ? <EmptyState icon={<CashRegisterIcon size={32} />} title="عملیاتی ثبت نشده است" action={createAction} /> :
          <Table stickyFirstColumn caption={operationLabels[kind]} className="[&_table]:min-w-[650px]"><THead><tr><TH>مرجع و تاریخ</TH><TH>حساب یا شخص</TH><TH>{kind === 'cash_count' ? 'مبلغ شمارش' : 'مبلغ'}</TH>
            {kind === 'cash_count' && <><TH>مانده دفتر</TH><TH>اختلاف</TH></>}<TH>وضعیت</TH></tr></THead>
            <tbody>{list.data.map((row) => <TR key={row.id}><TD><ButtonLink variant="ghost" className="justify-start px-0" href={`${base}/operations/${row.id}`}>{row.reference}</ButtonLink><p className="text-xs text-muted">{formatDate(row.document_date)}</p></TD>
              <TD>{scopes.data?.find((scope) => scope.id === row.scope_id)?.name ?? '—'}</TD>
              <TD className="whitespace-nowrap">{formatOrderAmount(row.payload.amount_irr)}</TD>
              {kind === 'cash_count' && <><TD>{row.payload.book_irr == null ? 'ناموجود' : formatOrderAmount(row.payload.book_irr)}</TD>
                <TD>{row.payload.difference_irr == null ? 'ناموجود' : formatOrderAmount(row.payload.difference_irr)}</TD></>}
              <TD><Badge tone={row.status === 'posted' || row.status === 'balanced' ? 'success' : row.status === 'draft' ? 'warning' : 'neutral'}>{documentStatusLabels[row.status]}</Badge></TD>
            </TR>)}</tbody>
          </Table>}
    </Panel>
    {creating && <CashOperationCreateDialog kind={kind} onClose={() => setCreating(false)} onCreated={(row) => router.push(`${base}/operations/${row.id}`)} />}
  </>;
}
