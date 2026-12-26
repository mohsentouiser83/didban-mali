'use client';

import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { CashOutIcon as CashRegisterIcon } from '@solar-icons/react/line-duotone/cash-out';
import { HandMoneyIcon as HandCoinsIcon } from '@solar-icons/react/line-duotone/hand-money';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { useState } from 'react';
import { Dialog } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { DetailFields } from '@/components/ui/detail';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataButton, TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useTreasuryActivity } from '@/hooks/use-treasury-activity';
import { errorField, errorMessage } from '@/lib/api/messages';
import type { InstrumentActivity } from '@/lib/api/treasury-documents';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';

export function TreasuryActivityView() {
  const { year } = useCompanyPeriod();
  return <TreasuryActivity key={year ?? "unselected"} />;
}

function TreasuryActivity() {
  const { company: { company_id: id }, can } = useCompany();
  const { allowed, loading, accounts, failures, branches, branchNames } = useTreasuryActivity();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected = accounts.find(row => row.instrument_id === selectedId);

  return <>
    <PageHeader title="گردش بانک و صندوق" icon={<BankIcon size={24} />} />
    <Panel className="grid gap-4">
      {!allowed ? <ErrorState message="مجوز مشاهده حساب لازم است." /> :
        loading ? <SkeletonRows /> : <>
        {failures.map(report => <div key={report.label} role="alert" className="flex flex-wrap items-center gap-3 text-sm text-danger">
          <span>گردش {report.label} در دسترس نیست. {errorField(report.error) === 'account_mapping'
            ? 'حساب دفتر برای این نوع حساب تعریف نشده است.'
            : errorMessage(report.error)}</span>
          <Button variant="secondary" onClick={report.reload}>تلاش مجدد</Button>
        </div>)}
        <CoverageNotice accounts={accounts} />
        {(accounts.length > 0 || !failures.length) && <Table stickyFirstColumn caption="مانده و گردش دفتر"
          statistics={{ metrics: [
            { label: 'تعداد حساب‌ها', kind: 'count', icon: WalletIcon },
            { label: 'بانک‌ها', kind: 'count', icon: BankIcon, group: 'bank_account' },
            { label: 'صندوق‌ها', kind: 'count', icon: CashRegisterIcon, group: 'cash_box' },
            { label: 'تنخواه‌ها', kind: 'count', icon: HandCoinsIcon, group: 'employee' },
          ] }}
          emptyContent={<EmptyState icon={<BankIcon size={40} />} title="حسابی ثبت نشده است" />}>
          <THead><tr>
            <TH>حساب یا شخص</TH><TH type="options">نوع حساب</TH><TH>گردش بدهکار</TH><TH>گردش بستانکار</TH>
            <TH>ماندهٔ بدهکار</TH><TH>ماندهٔ بستانکار</TH>
          </tr></THead>
          <tbody>{accounts.map(({ instrument_id: accountId, instrument_kind, name, typeLabel, ledger_position: position }) => (
            <TR key={accountId} statistics={{ groups: [instrument_kind] }} detail={() => setSelectedId(accountId)}>
              <TD>
                <TableDataButton aria-haspopup="dialog" aria-label={`ریز گردش ${name}`}
                  onClick={() => setSelectedId(accountId)}>
                  {name}
                </TableDataButton>
              </TD>
              <TD>{typeLabel}</TD>
              <TD>{money(position?.debit_irr)}</TD>
              <TD>{money(position?.credit_irr)}</TD>
              <TD>{money(position?.closing_debit_irr)}</TD>
              <TD>{money(position?.closing_credit_irr)}</TD>
            </TR>
          ))}</tbody>
        </Table>}
        <Dialog open={Boolean(selected)} placement="end" onClose={() => setSelectedId(null)}
          title={selected ? `ریز گردش ${selected.name}` : ''}
          description={selected && `از ${formatDate(selected.basis.start_date)} تا ${formatDate(selected.basis.end_date)}`}>
          {selected && <div className="space-y-4">
            <CoverageNotice accounts={[selected]} />
            <DetailFields className="sm:grid-cols-2" fields={[
              ['گردش بدهکار', money(selected.ledger_position?.debit_irr), 'amount'],
              ['گردش بستانکار', money(selected.ledger_position?.credit_irr), 'amount'],
              ['ماندهٔ بدهکار', money(selected.ledger_position?.closing_debit_irr), 'balance'],
              ['ماندهٔ بستانکار', money(selected.ledger_position?.closing_credit_irr), 'balance'],
            ]} />
            {Boolean(branches.error) && <ErrorState message={errorMessage(branches.error)}
              action={<Button onClick={branches.reload}>تلاش مجدد</Button>} />}
            <Table stickyFirstColumn caption="ریز گردش حساب" className="[&_table]:min-w-[700px]"
              emptyContent={<EmptyState icon={<BankIcon size={40} />} title="گردشی در بازهٔ انتخابی ثبت نشده است" />}>
              <THead><tr>
                <TH>سند</TH><TH>تاریخ</TH><TH>شعبه</TH><TH>شرح</TH><TH>بدهکار</TH><TH>بستانکار</TH>
              </tr></THead>
              <tbody>{selected.rows.map(row => <TR key={`${row.journal_id}:${row.position}`} detail={can('journals', 'view') ? `/companies/${id}/journals/${row.journal_id}` : undefined}>
                <TD>{can('journals', 'view')
                  ? <TableDataLink href={`/companies/${id}/journals/${row.journal_id}`}>{row.number}</TableDataLink>
                  : row.number}</TD>
                <TD>{formatDate(row.document_date)}</TD>
                <TD>{row.branch_id ? branchNames.get(row.branch_id) ?? 'ناموجود' : '—'}</TD>
                <TD>{row.description}</TD>
                <TD>{row.side === 'debit' ? formatOrderAmount(row.amount_irr) : '—'}</TD>
                <TD>{row.side === 'credit' ? formatOrderAmount(row.amount_irr) : '—'}</TD>
              </TR>)}</tbody>
            </Table>
          </div>}
        </Dialog>
      </>}
    </Panel>
  </>;
}

function money(value: string | undefined) {
  return value === undefined ? 'ناموجود' : formatOrderAmount(value);
}

function CoverageNotice({ accounts }: { accounts: InstrumentActivity[] }) {
  if (!accounts.some(account => account.basis.coverage_limited)) return null;
  const coverage = new Set(accounts.flatMap(account => account.basis.coverage_reasons));
  return <p className="text-sm text-warning">
    پوشش گزارش محدود است.{' '}
    {coverage.has('branch_scope') && 'فقط شعب مجاز در گزارش آمده‌اند. '}
    {coverage.has('confidential_scope') && 'بخشی از اسناد محرمانه قابل مشاهده نیست. '}
    {coverage.has('missing_period') && 'بخشی از بازه فاقد دورهٔ مالی است.'}
  </p>;
}
