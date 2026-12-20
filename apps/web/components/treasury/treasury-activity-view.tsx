'use client';

import { BankIcon } from '@phosphor-icons/react/dist/csr/Bank';
import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import { treasuryDocumentsApi, type ActivityInstrument } from '@/lib/api/treasury-documents';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';

const kinds = { cash_box: 'صندوق', bank_account: 'حساب بانکی', employee: 'تنخواه' };
const pageSize = 50;
export function TreasuryActivityView() {
  const { year } = useCompanyPeriod();
  return <TreasuryActivity key={year ?? "unselected"} />;
}

function TreasuryActivity() {
  const { company: { company_id: id }, can } = useCompany();
  const { period } = useCompanyPeriod();
  const [kind, setKind] = useState<ActivityInstrument>(() => can('cashboxes','view') ? 'cash_box' : can('bank_accounts','view') ? 'bank_account' : 'employee');
  const [instrument, setInstrument] = useState('');
  const [branch, setBranch] = useState('');
  const [start, setStart] = useState<string>();
  const [end, setEnd] = useState<string>();
  const [page, setPage] = useState(0);
  const startText = start ?? (period ? journalDateInput(period.start_date) : journalDateInput());
  const today = journalDateToIso(journalDateInput());
  const endText = end ?? (period && today && (period.end_date < today || period.start_date > today) ? journalDateInput(period.end_date) : journalDateInput());
  const startIso = journalDateToIso(startText);
  const endIso = journalDateToIso(endText);
  const valid = startIso && endIso && startIso <= endIso;
  const permissionModule = kind === 'cash_box' ? 'cashboxes' : kind === 'bank_account' ? 'bank_accounts' : 'payroll';
  const instruments = useResource(can(permissionModule,'view') ? `treasury-scope:${id}:${kind}` : null, (signal) => masterApi.list(id, kind, signal));
  const branches = useResource(can('branches','view') ? `treasury-branches:${id}` : null, (signal) => accessApi.listBranches(id, { signal }));
  const query = new URLSearchParams({ start_date: startIso ?? '', end_date: endIso ?? '', offset: String(page * pageSize), limit: String(pageSize + 1) });
  if (branch) query.set('branch_id', branch);
  const report = useResource(instrument && valid ? `treasury-activity:${id}:${kind}:${instrument}:${query}` : null,
    (signal) => treasuryDocumentsApi.activity(id, kind, instrument, query, signal));
  const data = report.data;
  const position = data?.ledger_position;
  const eligible = (instruments.data ?? []).filter((row) => !branch || !row.branch_id || row.branch_id === branch);
  const money = (value: string | undefined) => value === undefined ? 'ناموجود' : formatOrderAmount(value);

  return <>
    <PageHeader title="گردش حساب‌های خزانه‌داری" icon={<BankIcon size={24} />} />
    <Panel className="grid gap-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <SelectField id="treasury-activity-kind" label="نوع حساب" value={kind}
          options={Object.entries(kinds).filter(([value]) => can(value === 'cash_box' ? 'cashboxes' : value === 'bank_account' ? 'bank_accounts' : 'payroll','view')).map(([value,label]) => ({ value,label }))}
          onChange={(event) => { setKind(event.target.value as ActivityInstrument); setInstrument(''); setPage(0); }} />
        <SelectField id="treasury-activity-instrument" label="حساب یا شخص" value={instrument} placeholder="انتخاب"
          options={eligible.map((row) => ({ value: row.id, label: row.name }))} onChange={(event) => { setInstrument(event.target.value); setPage(0); }} />
        {branches.data?.length ? <SelectField id="treasury-activity-branch" label="شعبه" value={branch}
          options={[{ value: '', label: 'تمام شعب مجاز' }, ...branches.data.map((row) => ({ value: row.id, label: row.name }))]}
          onChange={(event) => { setBranch(event.target.value); setInstrument(''); setPage(0); }} /> : null}
        <TextField id="treasury-activity-start" label="از تاریخ (شمسی)" calendar ltr value={startText} onChange={(event) => { setStart(event.target.value); setPage(0); }} error={!startIso ? 'تاریخ معتبر وارد کنید.' : undefined} />
        <TextField id="treasury-activity-end" label="تا تاریخ (شمسی)" calendar ltr value={endText} onChange={(event) => { setEnd(event.target.value); setPage(0); }} error={!endIso || Boolean(startIso && endIso < startIso) ? 'تاریخ پایان معتبر وارد کنید.' : undefined} />
      </div>
      {!instrument && <EmptyState icon={<BankIcon size={40} weight="duotone" />} title="برای مشاهدهٔ گردش، حساب را انتخاب کنید" />}
      {instruments.error ? <ErrorState message={errorMessage(instruments.error)} action={<Button onClick={instruments.reload}>تلاش مجدد</Button>} /> : null}
      {report.loading ? <SkeletonRows /> : report.error ? <ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>} /> : data && <>
        <PanelTitle>مانده و گردش دفتر</PanelTitle>
        {data.basis.coverage_limited && <p className="text-sm text-warning">پوشش گزارش محدود است. {data.basis.coverage_reasons.includes('branch_scope') ? 'فقط شعب مجاز در گزارش آمده‌اند. ' : ''}{data.basis.coverage_reasons.includes('confidential_scope') ? 'بخشی از اسناد محرمانه قابل مشاهده نیست. ' : ''}{data.basis.coverage_reasons.includes('missing_period') ? 'بخشی از بازه فاقد دورهٔ مالی است.' : ''}</p>}
        <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[['گردش بدهکار', position?.debit_irr], ['گردش بستانکار', position?.credit_irr], ['ماندهٔ بدهکار', position?.closing_debit_irr], ['ماندهٔ بستانکار', position?.closing_credit_irr]].map(([label, amount]) =>
            <div key={label} className="rounded-panel bg-canvas p-3"><dt className="text-sm text-muted">{label}</dt><dd className="mt-2 text-lg font-semibold tabular-nums">{money(amount)}</dd></div>)}
        </dl>
        {<Table stickyFirstColumn caption="گردش ثبت‌شده خزانه‌داری" className="[&_table]:min-w-[600px]" emptyContent={<EmptyState icon={<BankIcon size={40} weight="duotone" />} title="گردشی در بازهٔ انتخابی ثبت نشده است" />}>
          <THead><tr><TH>سند</TH><TH>تاریخ</TH><TH>شرح</TH><TH>بدهکار</TH><TH>بستانکار</TH></tr></THead>
          <tbody>{data.rows.length ? data.rows.slice(0,pageSize).map((row) => <TR key={`${row.journal_id}:${row.position}`}>
            <TD>{can('journals','view') ? <ButtonLink variant="ghost" href={`/companies/${id}/journals/${row.journal_id}`}>{row.number}</ButtonLink> : row.number}</TD>
            <TD>{formatDate(row.document_date)}</TD><TD>{row.description}</TD><TD>{row.side === 'debit' ? formatOrderAmount(row.amount_irr) : '—'}</TD>
            <TD>{row.side === 'credit' ? formatOrderAmount(row.amount_irr) : '—'}</TD>
          </TR>) : null}</tbody></Table>}
        {(page > 0 || data.rows.length > pageSize) && <nav className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={() => setPage(page-1)}>قبلی</Button>
          <Button variant="secondary" disabled={data.rows.length <= pageSize} onClick={() => setPage(page+1)}>بعدی</Button></nav>}
      </>}
    </Panel>
  </>;
}
