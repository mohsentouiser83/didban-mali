'use client';

import { ArrowLeftDownIcon as ArrowDownLeftIcon } from '@solar-icons/react/linear/arrow-left-down';
import { ArrowRightUpIcon as ArrowUpRightIcon } from '@solar-icons/react/linear/arrow-right-up';
import { ClockCircleIcon as ClockIcon } from '@solar-icons/react/line-duotone/clock-circle';
import { ListUnorderedIcon as ListBulletsIcon } from '@solar-icons/react/linear/list-unordered';
import { UsersGroupTwoRoundedIcon as UsersIcon } from '@solar-icons/react/line-duotone/users-group-two-rounded';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';
import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useOpenItemsRegister } from '@/hooks/use-settlement-registers';
import { Dialog } from '@/components/ui/dialog';
import { useTreasuryBranchName } from '@/components/treasury/credit-controls';
import { TreasuryRecord } from '@/components/treasury/treasury-summary';
import { CreateSettlement } from './settlement-entry';
import { FinanceRowActions } from '@/components/finance-work/finance-row-actions';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataButton, TableDataLink } from '@/components/ui/table-data-link';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount, tradeOrderPath } from '@/lib/trade-orders';
import type { OrderKind } from '@/lib/api/trade-orders';

export function OpenItemsView({ kind }: { kind?: OrderKind }) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const scope = kind ? (kind === 'sale' ? 'receipt' : 'payment') : undefined;
  const { directions, result, asOf, query, rows, party, setParty, partyOptions, invoice, setInvoice } =
    useOpenItemsRegister(scope);
  const [creating, setCreating] = useState<(typeof rows)[number]>();
  const [selectedId, setSelectedId] = useState<string>();
  const selected = rows.find(row => row.invoice_id === selectedId);
  const branchName = useTreasuryBranchName(selected?.branch_id ?? null);
  const canFollowUp = can('reports', 'create');
  const canCreate = can('settlements', 'create');
  const showActions = canCreate || canFollowUp;
  if (!directions.length) return <EmptyState title="به این فهرست دسترسی ندارید." />;
  const buckets: Record<string, string> = {
    current: 'سررسید‌نشده', no_due_date: 'سررسید نامشخص', '1_30': '۱ تا ۳۰ روز',
    '31_60': '۳۱ تا ۶۰ روز', '61_90': '۶۱ تا ۹۰ روز', over_90: 'بیش از ۹۰ روز',
  };
  const title = directions.length === 2 ? 'مطالبات و بدهی‌های باز' : directions[0] === 'receipt' ? 'مطالبات باز' : 'بدهی‌های باز';
  const actions = invoice ? <Button variant="soft" onClick={() => setInvoice('')}>نمایش همهٔ صورت‌حساب‌ها</Button> : undefined;

  if (creating && canCreate && directions.includes(creating.direction)) return <CreateSettlement
    direction={creating.direction} initialParty={creating.counterparty_id} initialOrder={creating.order_id ?? undefined}
    initialBranch={creating.branch_id} initialCurrency={creating.currency_code}
    onClose={() => setCreating(undefined)}
    onCreated={item => {
      setCreating(undefined);
      const path = item.direction === 'receipt' ? 'receipts' : 'payments';
      router.push(`/companies/${id}/treasury/${path}?settlement=${item.id}`);
    }} />;

  return <>
    <PageHeader icon={<ReceiptIcon size={24} />} title={title} />
    {result.loading ? <SkeletonRows /> : result.error ? <ErrorState message={errorMessage(result.error)}
      action={<Button onClick={result.reload}>تلاش مجدد</Button>} /> : <>
      <TableToolbarScope>
        <Panel className="flex flex-col gap-4">
          {can('settlements', 'create') && <TableExchange>
            <WorkbookImportButton kind="opening-invoices" title="ورود ماندهٔ ریالی صورت‌حساب‌های افتتاحیه"
              label="ورود ماندهٔ ریالی افتتاحیه" onConfirmed={result.reload} />
            <WorkbookImportButton kind="opening-foreign-invoices" title="ورود ماندهٔ ارزی صورت‌حساب‌های افتتاحیه"
              label="ورود ماندهٔ ارزی افتتاحیه" onConfirmed={result.reload} />
          </TableExchange>}
          {can('settlements', 'export') && <TableExchange>
            {directions.map(direction => <TableDownloadLinks key={direction} query={query}
              label={direction === 'receipt' ? 'مطالبات باز' : 'بدهی‌های باز'}
              path={`/api/companies/${id}/exports/settlements/${direction}/open-items`} />)}
          </TableExchange>}
          <Table assistantRows stickyFirstColumn caption={title} searchScope="all" actions={actions}
            statistics={{ metrics: [
              { label: 'تعداد مانده‌های باز', kind: 'count', icon: ListBulletsIcon },
              directions.includes('receipt')
                ? { label: 'جمع مطالبات باز', kind: 'sum', group: 'receipt', icon: ArrowDownLeftIcon }
                : { label: 'سررسیدگذشته', kind: 'count', group: 'overdue', icon: ClockIcon },
              directions.includes('payment')
                ? { label: 'جمع بدهی‌های باز', kind: 'sum', group: 'payment', icon: ArrowUpRightIcon }
                : { label: 'سررسیدگذشته', kind: 'count', group: 'overdue', icon: ClockIcon },
              { label: 'طرف‌های حساب', kind: 'distinct', icon: UsersIcon, by: 'party' },
            ] }}
            serverFilters={{ 0: {
              value: partyOptions.find(row => row.id === party)?.label ?? '',
              options: partyOptions.map(row => row.label),
              onChange: value => setParty(partyOptions.find(row => row.label === value)?.id ?? ''),
            } }}
            emptyContent={<EmptyState icon={<ReceiptIcon size={40} />} title="مانده‌ای برای نمایش وجود ندارد" />}>
            <THead><tr>
              <TH type="options">طرف حساب</TH><TH type="options">نوع مانده</TH><TH>فاکتور</TH>
              <TH>تاریخ فاکتور</TH><TH>سررسید</TH><TH>مبلغ</TH><TH>تسویه</TH><TH>اعتبار</TH>
              <TH>ماندهٔ باز</TH><TH>روز تأخیر</TH><TH>گروه سنی</TH><TH>ماندهٔ ارزی</TH>
              {showActions && <TH className="w-px"><span className="sr-only">عملیات</span></TH>}
            </tr></THead>
            <tbody>{rows.map(row => {
              const { direction } = row;
              const kind = direction === 'receipt' ? 'sale' : 'purchase';
              const invoicePath = `${tradeOrderPath(id, kind)}/${row.order_id}/documents/invoice/${row.invoice_id}`;
              return <TR key={`${direction}:${row.invoice_id}`}
                statistics={{ groups: [direction, row.days_overdue !== null && row.days_overdue > 0 ? 'overdue' : 'other'], amountIrr: row.open_irr, ids: { party: row.counterparty_id } }}
                detail={row.order_id ? invoicePath : () => setSelectedId(row.invoice_id)}>
                <TD className="font-medium">{row.counterparty_name}</TD>
                <TD>{direction === 'receipt' ? 'طلب' : 'بدهی'}</TD>
                <TD>{row.order_id ? <TableDataLink href={invoicePath}>{row.invoice_reference}</TableDataLink>
                  : <TableDataButton onClick={() => setSelectedId(row.invoice_id)}>{row.invoice_reference}</TableDataButton>}</TD>
                <TD>{formatDate(row.invoice_date)}</TD>
                <TD>{row.due_date ? formatDate(row.due_date) : 'نامشخص'}</TD>
                <TD>{formatOrderAmount(row.amount_irr)}</TD>
                <TD>{formatOrderAmount(row.settled_irr)}</TD>
                <TD>{formatOrderAmount(row.credited_irr)}</TD>
                <TD>{formatOrderAmount(row.open_irr)}</TD>
                <TD>{row.days_overdue === null ? 'نامشخص' : toPersianDigits(String(row.days_overdue))}</TD>
                <TD>{buckets[row.aging_bucket] ?? row.aging_bucket}</TD>
                <TD>{row.open_original_amount !== null && row.currency_code ? <bdi>{row.open_original_amount} {row.currency_code}</bdi> : '—'}</TD>
                {showActions && <TD className="w-px whitespace-nowrap text-end">
                  <FinanceRowActions key={asOf} label={`عملیات ${row.invoice_reference}`}
                    actions={canCreate ? [{
                      id: 'payment', label: direction === 'receipt' ? 'ثبت دریافت' : 'ثبت پرداخت',
                      onSelect: () => setCreating(row),
                    }] : []}
                    work={canFollowUp ? row.work : undefined} workLabel="ثبت پیگیری"
                    automation={canFollowUp && row.open_irr !== '0' ? { kind: 'invoice', invoice: row, direction } : undefined} />
                </TD>}
              </TR>;
            })}</tbody>
          </Table>
        </Panel>
      </TableToolbarScope>
    </>}
    {selected && <Dialog open placement="end" title="ماندهٔ صورت‌حساب افتتاحیه" onClose={() => setSelectedId(undefined)}
      footer={canCreate && <Button onClick={() => { setSelectedId(undefined); setCreating(selected); }}>
        {selected.direction === 'receipt' ? 'ثبت دریافت' : 'ثبت پرداخت'}
      </Button>}>
      <TreasuryRecord embedded label={selected.direction === 'receipt' ? 'طلب باز' : 'بدهی باز'} amount={selected.open_irr}
        details={[
          ['مبلغ اولیه', formatOrderAmount(selected.amount_irr)],
          ['تسویه‌شده', formatOrderAmount(selected.settled_irr)],
          ['اعتبار', formatOrderAmount(selected.credited_irr)],
        ]}
        fields={[
          ['طرف حساب', selected.counterparty_name, 'person'],
          ['شعبه', branchName, 'branch'],
          ['صورت‌حساب', selected.invoice_reference, 'reference'],
          ['تاریخ', formatDate(selected.invoice_date), 'date'],
          ['سررسید', selected.due_date ? formatDate(selected.due_date) : 'نامشخص', 'schedule'],
          ['گروه سنی', buckets[selected.aging_bucket] ?? selected.aging_bucket, 'status'],
          ...(selected.currency_code && selected.open_original_amount !== null
            ? [['ماندهٔ ارزی', `${selected.open_original_amount} ${selected.currency_code}`, 'balance']] as const : []),
        ]} />
    </Dialog>}

  </>;
}
