'use client';

import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { FolderOpenIcon } from '@solar-icons/react/line-duotone/folder-open';
import { MinusCircleIcon } from '@solar-icons/react/linear/minus-circle';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { reconciliationReportsApi, type BankAccountStatus } from '@/lib/api/reconciliation';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { liquidityLabel } from '@/components/treasury/liquidity-shared';

const amount = (value: string | null | undefined) => value == null ? 'نامشخص' : formatOrderAmount(value);
const digits = (value: number) => toPersianDigits(String(value));
export function BankStatusView() {
  const { company: { company_id: id }, can } = useCompany();
  const [selected, setSelected] = useState<BankAccountStatus | null>(null);
  const iso = useReportDate('through');
  const report = useResource(iso ? `bank-reconciliation-status:${id}:${iso}` : null, signal => reconciliationReportsApi.bankStatus(id, iso!, '', signal));
  return <><PageHeader icon={<BankIcon size={24}/>} title="وضعیت تطبیق حساب‌های بانکی"/>
    <Panel className="grid gap-3">{report.loading ? <SkeletonRows/> : report.error ? <ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/> : !report.data ? <EmptyState icon={<BankIcon size={40}/>} title="حساب بانکی در دسترس نیست"/> : <><PanelTitle>گردش‌های ثبت‌شده تا {formatDate(report.data.through_value_date)}</PanelTitle><Table stickyFirstColumn caption="وضعیت هر حساب بانکی"
        statistics={{ metrics: [
          { label: 'تعداد حساب‌ها', kind: 'count', icon: WalletIcon },
          { label: 'دارای اقلام باز', kind: 'count', icon: FolderOpenIcon, group: 'open_items' },
          { label: 'تطبیق کامل', kind: 'count', icon: CheckCircleIcon, group: 'recorded_lines_matched' },
          { label: 'بدون گردش', kind: 'count', icon: MinusCircleIcon, group: 'no_statement_lines' },
        ] }} emptyContent={<EmptyState icon={<BankIcon size={40}/>} title="حساب بانکی در دسترس نیست"/>} className="[&_table]:min-w-[650px]"><THead><tr><TH>حساب</TH><TH>وضعیت</TH><TH>تعداد ردیف</TH><TH>واریز باز</TH><TH>برداشت باز</TH><TH>قدیمی‌ترین ردیف باز</TH><TH className="w-px"><span className="sr-only">جزئیات</span></TH></tr></THead><tbody>{report.data.accounts.map(row => <TR key={row.bank_account_id} statistics={{ groups: [row.statement_status] }}><TD>{row.name}<p className="text-xs text-muted"><bdi>{row.code} · {row.currency_code}</bdi></p></TD><TD value={liquidityLabel(row.statement_status)}><Badge tone={row.statement_status === 'recorded_lines_matched' ? 'success' : row.statement_status === 'open_items' ? 'warning' : 'neutral'}>{liquidityLabel(row.statement_status)}</Badge></TD><TD>{row.statement_activity ? digits(row.statement_activity.line_count) : '—'}</TD><TD>{amount(row.statement_activity?.open.deposits_irr)}</TD><TD>{amount(row.statement_activity?.open.withdrawals_irr)}</TD><TD>{row.statement_activity?.oldest_open_value_date ? formatDate(row.statement_activity.oldest_open_value_date) : '—'}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.name}`} actions={[{ id: 'details', label: "جزئیات", onSelect: () => setSelected(row) }]}/></TD></TR>)}</tbody></Table></>}</Panel>
    <DialogPresence>{selected && <Dialog open placement="end" title={selected.name} onClose={() => setSelected(null)}><div className="grid gap-3"><Badge>{liquidityLabel(selected.statement_status)}</Badge><p className="text-sm text-warning">{selected.balance_limitation === 'missing_verified_balance_anchor' ? 'مانده واقعی حساب از گردش‌های ثبت‌شده به تنهایی قابل احراز نیست.' : 'ارز حساب خارج از پوشش این گزارش است.'}</p>{selected.statement_activity && <><p className="text-sm">{formatDate(selected.statement_activity.first_value_date)} تا {formatDate(selected.statement_activity.last_value_date)}</p><Table caption="مبالغ به تفکیک وضعیت" actions={can('reconciliation','export') && iso && selected.statement_activity && <TableDownloadLinks path={`/api/companies/${id}/exports/reconciliation/open-items`} query={new URLSearchParams({bank_account_id:selected.bank_account_id,through_value_date:iso})} label="اقلام باز"/>}><THead><tr><TH>وضعیت</TH><TH>واریز</TH><TH>برداشت</TH></tr></THead><tbody>{(['recorded', 'matched', 'open', 'explained'] as const).map(key => <TR key={key}><TD>{{ recorded: 'ثبت‌شده', matched: 'تطبیق‌شده', open: 'باز', explained: 'توضیح‌داده‌شده' }[key]}</TD><TD>{amount(selected.statement_activity![key].deposits_irr)}</TD><TD>{amount(selected.statement_activity![key].withdrawals_irr)}</TD></TR>)}</tbody></Table></>}<div className="flex flex-wrap gap-2"><ButtonLink href={`/companies/${id}/reconciliation?account=${selected.bank_account_id}&through=${iso}`}>بررسی تراکنش‌های حساب</ButtonLink></div></div></Dialog>}</DialogPresence>
  </>;
}
