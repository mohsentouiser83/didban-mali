'use client';

import { ArrowsLeftRightIcon } from '@phosphor-icons/react/dist/csr/ArrowsLeftRight';
import { BankIcon } from '@phosphor-icons/react/dist/csr/Bank';
import { useState } from 'react';
import { FinanceWorkAction } from '@/components/finance-work/work-case-form';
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
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import { masterApi } from '@/lib/api/master-data';
import { reconciliationReportsApi, type BankAccountStatus, type ReconciliationDifference, type ReconciliationKind } from '@/lib/api/reconciliation';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { liquidityLabel } from '@/components/treasury/liquidity-shared';

const amount = (value: string | null | undefined) => value == null ? 'نامشخص' : formatOrderAmount(value);
const digits = (value: number) => toPersianDigits(String(value));
const titles = { inventory: 'مغایرت موجودی با دفتر کل', receipt: 'مغایرت مطالبات با دفتر کل', payment: 'مغایرت بدهی‌ها با دفتر کل' };
const statuses = { matched: 'تطبیق‌شده', differences: 'دارای اختلاف', no_activity: 'فاقد گردش', missing_trade_account: 'حساب کنترل تجاری تعریف نشده', missing_inventory_account: 'حساب کنترل موجودی تعریف نشده' };
const coverageLabels: Record<string, string> = { missing_trade_account: statuses.missing_trade_account, missing_inventory_account: statuses.missing_inventory_account };

export function LedgerReconciliationView({ kind }: { kind: ReconciliationKind }) {
  const { company: { company_id: id }, can, access } = useCompany();
  const iso = useReportDate('through');
  const [pageDate, setPageDate] = useState(iso);
  const [branch, setBranch] = useState(''), [party, setParty] = useState(''), [page, setPage] = useState(0), [selected, setSelected] = useState<ReconciliationDifference | null>(null);
  if (pageDate !== iso) { setPageDate(iso); setPage(0); setSelected(null); }
  const branches = useResource(can('branches', 'view') ? `reconciliation-branches:${id}` : null, signal => accessApi.listBranches(id, { signal }));
  const parties = useResource(kind !== 'inventory' && can('counterparties', 'view') ? `reconciliation-parties:${id}` : null, signal => masterApi.list(id, 'counterparty', signal));
  const accounts = useResource(can('chart_of_accounts', 'view') ? `reconciliation-chart:${id}` : null, signal => chartApi.accounts(id, { signal }));
  const report = useResource(iso ? `ledger-reconciliation:${id}:${kind}:${iso}:${branch}:${party}:${page}` : null, signal => reconciliationReportsApi.ledger(id, kind, iso!, branch, party, page * 50, signal));
  const row = report.data;
  const branchName = (value: string | null) => value ? branches.data?.find(branch => branch.id === value)?.name ?? value : 'سطح شرکت';
  const partyName = (value: string | null | undefined) => value ? parties.data?.find(party => party.id === value)?.name ?? value : 'نامشخص';
  const branchOptions = (branches.data ?? []).filter(option => access?.branch_scope === 'all' || access?.branch_ids.includes(option.id)).map(option => ({ value: option.id, label: `${option.name} · ${option.code}` }));
  const partyOptions = (parties.data ?? []).map(option => ({ value: option.id, label: `${option.name} · ${option.code}` }));
  const branchFilter = { value: branchOptions.find(option => option.value === branch)?.label ?? '', options: branchOptions.map(option => option.label), onChange: (value: string) => { setBranch(branchOptions.find(option => option.label === value)?.value ?? ''); setPage(0); } };
  const partyFilter = { value: partyOptions.find(option => option.value === party)?.label ?? '', options: partyOptions.map(option => option.label), onChange: (value: string) => { setParty(partyOptions.find(option => option.label === value)?.value ?? ''); setPage(0); } };
  const scopeFilters: Record<number, typeof branchFilter> = { 1: branchFilter };
  if (kind !== 'inventory') scopeFilters[2] = partyFilter;
  return <><PageHeader icon={<ArrowsLeftRightIcon size={24}/>} title={titles[kind]}/>

    {row && !report.loading && !report.error && <Panel className="grid gap-3"><div className="flex flex-wrap items-center justify-between gap-2"><PanelTitle>کنترل مانده تا {formatDate(row.through_date)}</PanelTitle><div className="flex flex-wrap items-center gap-2"><Badge tone={row.status === 'matched' ? 'success' : row.status === 'no_activity' ? 'neutral' : 'warning'}>{statuses[row.status]}</Badge>
      {kind === 'inventory' && !branch && row.discrepancy_count > 0 && <FinanceWorkAction key={row.through_date} source={{kind:'inventory_difference',as_of:row.through_date}} label="پیگیری مغایرت"/>}</div></div><div className="grid gap-3 sm:grid-cols-3">{[[kind === 'inventory' ? 'ارزش موجودی' : 'مانده معین طرف حساب', row.stock_irr ?? row.subledger_irr], ['مانده دفتر کل', row.ledger_irr], ['اختلاف خالص', row.difference_irr]].map(([label, value]) => <div key={label} className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">{label}</p><p className="text-xl font-medium tabular-nums">{amount(value)}</p></div>)}</div><p className="text-sm text-muted">{digits(row.discrepancy_count)} ردیف دارای اختلاف · نسخه سیاست {digits(row.policy_version)}</p>{row.coverage_limits.map(limit => <p key={limit} className="text-sm text-warning">{coverageLabels[limit] ?? liquidityLabel(limit)}</p>)}{row.control_account_ids.length > 0 && <p className="text-sm text-muted">حساب‌های کنترل: {row.control_account_ids.map(key => { const account = accounts.data?.find(account => account.id === key); return account ? `${account.code} · ${account.title}` : key; }).join('، ')}</p>}</Panel>}
    <Panel className="grid gap-3"><PanelTitle>ردیف‌های مغایرت</PanelTitle>{<Table stickyFirstColumn caption="جزئیات مغایرت با دفتر کل" className="[&_table]:min-w-[700px]" serverFilters={scopeFilters} emptyContent={report.loading ? <SkeletonRows/> : report.error ? <ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/> : <EmptyState icon={<ArrowsLeftRightIcon size={40} weight="duotone"/>} title="ردیف مغایرتی در این محدوده یافت نشد"/>}><THead><tr><TH type="date">تاریخ</TH><TH type="options">شعبه</TH>{kind !== 'inventory' && <TH>طرف حساب</TH>}<TH>مبنای معین</TH><TH>دفتر کل</TH><TH>اختلاف</TH><TH className="w-px"><span className="sr-only">شواهد</span></TH></tr></THead><tbody>{row && !report.loading && !report.error ? row.differences.map((item, index) => <TR key={`${item.journal_id}:${item.branch_id}:${item.counterparty_id}:${index}`}><TD>{formatDate(item.document_date)}</TD><TD value={branchOptions.find(option => option.value === item.branch_id)?.label ?? branchName(item.branch_id)}>{branchName(item.branch_id)}</TD>{kind !== 'inventory' && <TD value={partyOptions.find(option => option.value === item.counterparty_id)?.label ?? partyName(item.counterparty_id)}>{partyName(item.counterparty_id)}</TD>}<TD>{amount(item.stock_irr ?? item.subledger_irr)}</TD><TD>{amount(item.ledger_irr)}</TD><TD className="text-warning">{amount(item.difference_irr)}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${String(index + 1)}`} actions={[{ id: 'details', label: "جزئیات", onSelect: () => setSelected(item) }]}/></TD></TR>) : null}</tbody></Table>}{row && (page > 0 || row.discrepancy_count > 50) && <div className="flex items-center gap-2"><Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>قبلی</Button><span className="text-sm text-muted">صفحه {digits(page + 1)}</span><Button variant="secondary" disabled={(page + 1) * 50 >= row.discrepancy_count} onClick={() => setPage(page + 1)}>بعدی</Button></div>}</Panel>
    <DialogPresence>{selected && <Dialog open placement="end" title="شواهد ردیف مغایرت" onClose={() => setSelected(null)}><div className="grid gap-3"><p className="text-sm">{formatDate(selected.document_date)} · {branchName(selected.branch_id)}</p><p className="text-sm">اختلاف {amount(selected.difference_irr)}</p>{selected.journal_id && can('journals', 'view') && <ButtonLink href={`/companies/${id}/journals/${selected.journal_id}`}>مشاهده سند حسابداری</ButtonLink>}{selected.source_document_ids.length > 0 && <><p className="text-sm text-muted">شناسه مدارک مبدأ</p><ul className="grid gap-1 text-sm">{selected.source_document_ids.map(key => <li key={key}><bdi className="break-all">{key}</bdi></li>)}</ul></>}</div></Dialog>}</DialogPresence>
  </>;
}

export function BankStatusView() {
  const { company: { company_id: id }, can } = useCompany();
  const [selected, setSelected] = useState<BankAccountStatus | null>(null);
  const iso = useReportDate('through');
  const report = useResource(iso ? `bank-reconciliation-status:${id}:${iso}` : null, signal => reconciliationReportsApi.bankStatus(id, iso!, '', signal));
  return <><PageHeader icon={<BankIcon size={24}/>} title="وضعیت تطبیق حساب‌های بانکی"/>
    <Panel className="grid gap-3">{report.loading ? <SkeletonRows/> : report.error ? <ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/> : !report.data ? <EmptyState icon={<BankIcon size={40} weight="duotone"/>} title="حساب بانکی در دسترس نیست"/> : <><PanelTitle>گردش‌های ثبت‌شده تا {formatDate(report.data.through_value_date)}</PanelTitle><Table stickyFirstColumn caption="وضعیت هر حساب بانکی" emptyContent={<EmptyState icon={<BankIcon size={40} weight="duotone"/>} title="حساب بانکی در دسترس نیست"/>} className="[&_table]:min-w-[650px]"><THead><tr><TH>حساب</TH><TH>وضعیت</TH><TH>تعداد ردیف</TH><TH>واریز باز</TH><TH>برداشت باز</TH><TH>قدیمی‌ترین ردیف باز</TH><TH className="w-px"><span className="sr-only">جزئیات</span></TH></tr></THead><tbody>{report.data.accounts.map(row => <TR key={row.bank_account_id}><TD>{row.name}<p className="text-xs text-muted"><bdi>{row.code} · {row.currency_code}</bdi></p></TD><TD><Badge tone={row.statement_status === 'recorded_lines_matched' ? 'success' : row.statement_status === 'open_items' ? 'warning' : 'neutral'}>{liquidityLabel(row.statement_status)}</Badge></TD><TD>{row.statement_activity ? digits(row.statement_activity.line_count) : '—'}</TD><TD>{amount(row.statement_activity?.open.deposits_irr)}</TD><TD>{amount(row.statement_activity?.open.withdrawals_irr)}</TD><TD>{row.statement_activity?.oldest_open_value_date ? formatDate(row.statement_activity.oldest_open_value_date) : '—'}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.name}`} actions={[{ id: 'details', label: "جزئیات", onSelect: () => setSelected(row) }]}/></TD></TR>)}</tbody></Table></>}</Panel>
    <DialogPresence>{selected && <Dialog open placement="end" title={selected.name} onClose={() => setSelected(null)}><div className="grid gap-3"><Badge>{liquidityLabel(selected.statement_status)}</Badge><p className="text-sm text-warning">{selected.balance_limitation === 'missing_verified_balance_anchor' ? 'مانده واقعی حساب از گردش‌های ثبت‌شده به تنهایی قابل احراز نیست.' : 'ارز حساب خارج از پوشش این گزارش است.'}</p>{selected.statement_activity && <><p className="text-sm">{formatDate(selected.statement_activity.first_value_date)} تا {formatDate(selected.statement_activity.last_value_date)}</p><Table caption="مبالغ به تفکیک وضعیت" actions={can('reconciliation','export') && iso && selected.statement_activity && <TableDownloadLinks path={`/api/companies/${id}/exports/reconciliation/open-items`} query={new URLSearchParams({bank_account_id:selected.bank_account_id,through_value_date:iso})} label="اقلام باز"/>}><THead><tr><TH>وضعیت</TH><TH>واریز</TH><TH>برداشت</TH></tr></THead><tbody>{(['recorded', 'matched', 'open', 'explained'] as const).map(key => <TR key={key}><TD>{{ recorded: 'ثبت‌شده', matched: 'تطبیق‌شده', open: 'باز', explained: 'توضیح‌داده‌شده' }[key]}</TD><TD>{amount(selected.statement_activity![key].deposits_irr)}</TD><TD>{amount(selected.statement_activity![key].withdrawals_irr)}</TD></TR>)}</tbody></Table></>}<div className="flex flex-wrap gap-2"><ButtonLink href={`/companies/${id}/reconciliation?account=${selected.bank_account_id}&through=${iso}`}>بررسی تراکنش‌های حساب</ButtonLink></div></div></Dialog>}</DialogPresence>
  </>;
}
