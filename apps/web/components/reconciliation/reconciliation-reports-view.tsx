'use client';

import { ArrowsLeftRightIcon, BankIcon } from '@phosphor-icons/react';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { FinanceWorkAction } from '@/components/finance-work/work-case-form';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import { masterApi } from '@/lib/api/master-data';
import { reconciliationReportsApi, type BankAccountStatus, type ReconciliationDifference, type ReconciliationKind } from '@/lib/api/reconciliation';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { liquidityLabel } from '@/components/treasury/liquidity-shared';

const amount = (value: string | null | undefined) => value == null ? 'نامشخص' : formatOrderAmount(value);
const digits = (value: number) => toPersianDigits(String(value));
const titles = { inventory: 'مغایرت موجودی با دفتر کل', receipt: 'مغایرت مطالبات با دفتر کل', payment: 'مغایرت بدهی‌ها با دفتر کل' };
const statuses = { matched: 'تطبیق‌شده', differences: 'دارای اختلاف', no_activity: 'فاقد گردش', missing_trade_account: 'حساب کنترل تجاری تعریف نشده', missing_inventory_account: 'حساب کنترل موجودی تعریف نشده' };
const coverageLabels: Record<string, string> = { missing_trade_account: statuses.missing_trade_account, missing_inventory_account: statuses.missing_inventory_account };

export function ReconciliationReportLinks() {
  const { company: { company_id: id }, can } = useCompany();
  const base = `/companies/${id}/reconciliation`;
  return <div className="flex flex-wrap gap-2">{can('bank_accounts', 'view') && <ButtonLink href={`${base}/bank-status`}>وضعیت حساب‌های بانکی</ButtonLink>}{can('reports', 'view') && can('inventory', 'view') && <ButtonLink href={`${base}/inventory`}>موجودی و دفتر کل</ButtonLink>}{can('reports', 'view') && can('settlements', 'view') && can('counterparties', 'view') && <>{can('sales', 'view') && <ButtonLink href={`${base}/receipt`}>مطالبات و دفتر کل</ButtonLink>}{can('purchasing', 'view') && <ButtonLink href={`${base}/payment`}>بدهی‌ها و دفتر کل</ButtonLink>}</>}{can('tax', 'view') && can('journals', 'view') && <ButtonLink href={`/companies/${id}/tax/fiscal-comparisons`}>تطبیق سامانه مؤدیان</ButtonLink>}</div>;
}

export function LedgerReconciliationView({ kind }: { kind: ReconciliationKind }) {
  const { company: { company_id: id }, can, access } = useCompany();
  const params = useSearchParams();
  const [date, setDate] = useState(() => journalDateInput(params.get('through') ?? undefined)), [branch, setBranch] = useState(''), [party, setParty] = useState(''), [page, setPage] = useState(0), [selected, setSelected] = useState<ReconciliationDifference | null>(null);
  const iso = journalDateToIso(date);
  const branches = useResource(can('branches', 'view') ? `reconciliation-branches:${id}` : null, signal => accessApi.listBranches(id, { signal }));
  const parties = useResource(kind !== 'inventory' && can('counterparties', 'view') ? `reconciliation-parties:${id}` : null, signal => masterApi.list(id, 'counterparty', signal));
  const accounts = useResource(can('chart_of_accounts', 'view') ? `reconciliation-chart:${id}` : null, signal => chartApi.accounts(id, { signal }));
  const report = useResource(iso ? `ledger-reconciliation:${id}:${kind}:${iso}:${branch}:${party}:${page}` : null, signal => reconciliationReportsApi.ledger(id, kind, iso!, branch, party, page * 50, signal));
  const row = report.data;
  const branchName = (value: string | null) => value ? branches.data?.find(branch => branch.id === value)?.name ?? value : 'سطح شرکت';
  const partyName = (value: string | null | undefined) => value ? parties.data?.find(party => party.id === value)?.name ?? value : 'نامشخص';
  return <><PageHeader icon={<ArrowsLeftRightIcon size={24}/>} title={titles[kind]} actions={<ButtonLink href={`/companies/${id}/reconciliation`}>مغایرت‌گیری بانکی</ButtonLink>}/>
    <Panel className="grid gap-3"><ReconciliationReportLinks/><div className="grid gap-3 sm:grid-cols-3"><TextField id="ledger-reconciliation-date" label="تا تاریخ (شمسی)" ltr value={date} error={!iso ? 'تاریخ معتبر وارد کنید.' : undefined} onChange={event => { setDate(event.target.value); setPage(0); }}/><SelectField id="ledger-reconciliation-branch" label="شعبه" value={branch} options={[{ value: '', label: 'همه شعب مجاز' }, ...(branches.data ?? []).filter(branch => access?.branch_scope === 'all' || access?.branch_ids.includes(branch.id)).map(branch => ({ value: branch.id, label: branch.name }))]} onChange={event => { setBranch(event.target.value); setPage(0); }}/>{kind !== 'inventory' && <SelectField id="ledger-reconciliation-party" label="طرف حساب" value={party} options={[{ value: '', label: 'همه طرف‌های حساب' }, ...(parties.data ?? []).map(party => ({ value: party.id, label: party.name }))]} onChange={event => { setParty(event.target.value); setPage(0); }}/>}</div></Panel>
    {report.loading ? <Panel><SkeletonRows/></Panel> : report.error ? <Panel><ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/></Panel> : row && <><Panel className="grid gap-3"><div className="flex flex-wrap items-center justify-between gap-2"><PanelTitle>کنترل مانده تا {formatDate(row.through_date)}</PanelTitle><div className="flex flex-wrap items-center gap-2"><Badge tone={row.status === 'matched' ? 'success' : row.status === 'no_activity' ? 'neutral' : 'warning'}>{statuses[row.status]}</Badge>
      {kind === 'inventory' && !branch && row.discrepancy_count > 0 && <FinanceWorkAction key={row.through_date} source={{kind:'inventory_difference',as_of:row.through_date}} label="پیگیری مغایرت"/>}</div></div><div className="grid gap-3 sm:grid-cols-3">{[[kind === 'inventory' ? 'ارزش موجودی' : 'مانده معین طرف حساب', row.stock_irr ?? row.subledger_irr], ['مانده دفتر کل', row.ledger_irr], ['اختلاف خالص', row.difference_irr]].map(([label, value]) => <div key={label} className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">{label}</p><p className="text-xl font-medium tabular-nums">{amount(value)}</p></div>)}</div><p className="text-sm text-muted">{digits(row.discrepancy_count)} ردیف دارای اختلاف · نسخه سیاست {digits(row.policy_version)}</p>{row.coverage_limits.map(limit => <p key={limit} className="text-sm text-warning">{coverageLabels[limit] ?? liquidityLabel(limit)}</p>)}{row.control_account_ids.length > 0 && <p className="text-sm text-muted">حساب‌های کنترل: {row.control_account_ids.map(key => { const account = accounts.data?.find(account => account.id === key); return account ? `${account.code} · ${account.title}` : key; }).join('، ')}</p>}</Panel>
    <Panel className="grid gap-3"><PanelTitle>ردیف‌های مغایرت</PanelTitle>{row.differences.length ? <Table stickyFirstColumn caption="جزئیات مغایرت با دفتر کل" className="[&_table]:min-w-[700px]"><THead><tr><TH>تاریخ و شعبه</TH>{kind !== 'inventory' && <TH>طرف حساب</TH>}<TH>مبنای معین</TH><TH>دفتر کل</TH><TH>اختلاف</TH><TH>شواهد</TH></tr></THead><tbody>{row.differences.map((item, index) => <TR key={`${item.journal_id}:${item.branch_id}:${item.counterparty_id}:${index}`}><TD>{formatDate(item.document_date)}<p className="text-xs text-muted break-all">{branchName(item.branch_id)}</p></TD>{kind !== 'inventory' && <TD>{partyName(item.counterparty_id)}</TD>}<TD>{amount(item.stock_irr ?? item.subledger_irr)}</TD><TD>{amount(item.ledger_irr)}</TD><TD className="text-warning">{amount(item.difference_irr)}</TD><TD><Button variant="ghost" onClick={() => setSelected(item)}>جزئیات</Button></TD></TR>)}</tbody></Table> : <EmptyState icon={<ArrowsLeftRightIcon size={28}/>} title="ردیف مغایرتی در این محدوده یافت نشد"/>}{(page > 0 || row.discrepancy_count > 50) && <div className="flex items-center gap-2"><Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>قبلی</Button><span className="text-sm text-muted">صفحه {digits(page + 1)}</span><Button variant="secondary" disabled={(page + 1) * 50 >= row.discrepancy_count} onClick={() => setPage(page + 1)}>بعدی</Button></div>}</Panel></>}
    {selected && <Dialog open title="شواهد ردیف مغایرت" onClose={() => setSelected(null)}><div className="grid gap-3"><p className="text-sm">{formatDate(selected.document_date)} · {branchName(selected.branch_id)}</p><p className="text-sm">اختلاف {amount(selected.difference_irr)}</p>{selected.journal_id && can('journals', 'view') && <ButtonLink href={`/companies/${id}/journals/${selected.journal_id}`}>مشاهده سند حسابداری</ButtonLink>}{selected.source_document_ids.length > 0 && <><p className="text-sm text-muted">شناسه مدارک مبدأ</p><ul className="grid gap-1 text-sm">{selected.source_document_ids.map(key => <li key={key}><bdi className="break-all">{key}</bdi></li>)}</ul></>}</div></Dialog>}
  </>;
}

export function BankStatusView() {
  const { company: { company_id: id }, can } = useCompany();
  const params = useSearchParams();
  const [date, setDate] = useState(() => journalDateInput(params.get('through') ?? undefined)), [selected, setSelected] = useState<BankAccountStatus | null>(null);
  const iso = journalDateToIso(date);
  const report = useResource(iso ? `bank-reconciliation-status:${id}:${iso}` : null, signal => reconciliationReportsApi.bankStatus(id, iso!, '', signal));
  return <><PageHeader icon={<BankIcon size={24}/>} title="وضعیت تطبیق حساب‌های بانکی" actions={<ButtonLink href={`/companies/${id}/reconciliation`}>تراکنش‌های بانکی</ButtonLink>}/><Panel className="grid gap-3"><ReconciliationReportLinks/><div className="max-w-xs"><TextField id="bank-status-date" label="تا تاریخ ارزش (شمسی)" ltr value={date} error={!iso ? 'تاریخ معتبر وارد کنید.' : undefined} onChange={event => setDate(event.target.value)}/></div></Panel>
    <Panel className="grid gap-3">{report.loading ? <SkeletonRows/> : report.error ? <ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/> : !report.data?.accounts.length ? <EmptyState icon={<BankIcon size={28}/>} title="حساب بانکی در دسترس نیست"/> : <><PanelTitle>گردش‌های ثبت‌شده تا {formatDate(report.data.through_value_date)}</PanelTitle><Table stickyFirstColumn caption="وضعیت هر حساب بانکی" className="[&_table]:min-w-[650px]"><THead><tr><TH>حساب</TH><TH>وضعیت</TH><TH>تعداد ردیف</TH><TH>واریز باز</TH><TH>برداشت باز</TH><TH>قدیمی‌ترین ردیف باز</TH><TH>جزئیات</TH></tr></THead><tbody>{report.data.accounts.map(row => <TR key={row.bank_account_id}><TD>{row.name}<p className="text-xs text-muted"><bdi>{row.code} · {row.currency_code}</bdi></p></TD><TD><Badge tone={row.statement_status === 'recorded_lines_matched' ? 'success' : row.statement_status === 'open_items' ? 'warning' : 'neutral'}>{liquidityLabel(row.statement_status)}</Badge></TD><TD>{row.statement_activity ? digits(row.statement_activity.line_count) : '—'}</TD><TD>{amount(row.statement_activity?.open.deposits_irr)}</TD><TD>{amount(row.statement_activity?.open.withdrawals_irr)}</TD><TD>{row.statement_activity?.oldest_open_value_date ? formatDate(row.statement_activity.oldest_open_value_date) : '—'}</TD><TD><Button variant="ghost" onClick={() => setSelected(row)}>جزئیات</Button></TD></TR>)}</tbody></Table></>}</Panel>
    {selected && <Dialog open title={selected.name} onClose={() => setSelected(null)}><div className="grid gap-3"><Badge>{liquidityLabel(selected.statement_status)}</Badge><p className="text-sm text-warning">{selected.balance_limitation === 'missing_verified_balance_anchor' ? 'مانده واقعی حساب از گردش‌های ثبت‌شده به تنهایی قابل احراز نیست.' : 'ارز حساب خارج از پوشش این گزارش است.'}</p>{selected.statement_activity && <><p className="text-sm">{formatDate(selected.statement_activity.first_value_date)} تا {formatDate(selected.statement_activity.last_value_date)}</p><Table caption="مبالغ به تفکیک وضعیت"><THead><tr><TH>وضعیت</TH><TH>واریز</TH><TH>برداشت</TH></tr></THead><tbody>{(['recorded', 'matched', 'open', 'explained'] as const).map(key => <TR key={key}><TD>{{ recorded: 'ثبت‌شده', matched: 'تطبیق‌شده', open: 'باز', explained: 'توضیح‌داده‌شده' }[key]}</TD><TD>{amount(selected.statement_activity![key].deposits_irr)}</TD><TD>{amount(selected.statement_activity![key].withdrawals_irr)}</TD></TR>)}</tbody></Table></>}<div className="flex flex-wrap gap-2"><ButtonLink href={`/companies/${id}/reconciliation?account=${selected.bank_account_id}&through=${iso}`}>بررسی تراکنش‌های حساب</ButtonLink>{can('reconciliation','export') && iso && selected.statement_activity && <TableDownloadLinks path={`/api/companies/${id}/exports/reconciliation/open-items`} query={new URLSearchParams({bank_account_id:selected.bank_account_id,through_value_date:iso})} label="اقلام باز"/>}</div></div></Dialog>}
  </>;
}
