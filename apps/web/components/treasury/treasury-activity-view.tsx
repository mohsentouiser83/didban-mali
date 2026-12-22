'use client';

import { SectionTabs, TabContent } from '@/components/ui/section-tabs';

import { ViewTabs } from '@/components/ui/selection';
import { BankIcon } from '@phosphor-icons/react/dist/csr/Bank';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { TreasuryRegisterNavigation } from '@/components/treasury/treasury-register-navigation';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import { treasuryDocumentsApi, type ActivityInstrument } from '@/lib/api/treasury-documents';
import { formatDate } from '@/lib/format';
import { useReportRange } from '@/components/workspace/workspace-report-date';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';

const kinds = { cash_box: 'صندوق', bank_account: 'حساب بانکی', employee: 'تنخواه' };
export function TreasuryActivityView() {
  const { year } = useCompanyPeriod();
  return <TreasuryActivity key={year ?? "unselected"} />;
}

function TreasuryActivity() {
  const { company: { company_id: id }, can } = useCompany();
  const { range } = useReportRange();
  const [kind, setKind] = useState<ActivityInstrument>(() => can('cashboxes','view') ? 'cash_box' : can('bank_accounts','view') ? 'bank_account' : 'employee');
  const today = journalDateToIso(journalDateInput())!;
  const startIso = range?.start_date ?? today;
  const endIso = range?.end_date ?? today;
  const valid = startIso && endIso && startIso <= endIso;
  const permissionModule = kind === 'cash_box' ? 'cashboxes' : kind === 'bank_account' ? 'bank_accounts' : 'payroll';
  const instruments = useResource(can(permissionModule,'view') ? `treasury-scope:${id}:${kind}` : null, (signal) => masterApi.list(id, kind, signal));
  const branches = useResource(can('branches','view') ? `treasury-branches:${id}` : null, (signal) => accessApi.listBranches(id, { signal }));
  const query = new URLSearchParams({start_date:startIso,end_date:endIso});
  const report = useResource(can(permissionModule,'view')&&valid ? `treasury-activity:${id}:${kind}:${query}` : null,
    signal=>treasuryDocumentsApi.allActivity(id,kind,query,signal));
  const data = report.data;
  const coverage = new Set(data?.flatMap(row=>row.basis.coverage_reasons));
  const instrumentName=(key:string)=>instruments.data?.find(row=>row.id===key)?.name??key;
  const money = (value: string | undefined) => value === undefined ? 'ناموجود' : formatOrderAmount(value);

  return <>
    <PageHeader title="گردش بانک و صندوق" icon={<BankIcon size={24} />} />
    <TreasuryRegisterNavigation current={'activity'} />
    <Panel className="grid gap-4">
      <ViewTabs label="نوع حساب" value={kind} options={Object.entries(kinds).filter(([value]) => can(value === 'cash_box' ? 'cashboxes' : value === 'bank_account' ? 'bank_accounts' : 'payroll','view')).map(([value,label]) => ({ value,label }))} onChange={value => setKind(value as ActivityInstrument)}/>
      <TabContent value={kind} className="grid gap-4">{!can(permissionModule,'view')?<ErrorState message="مجوز مشاهده حساب لازم است."/>:
        instruments.loading||branches.loading||report.loading?<SkeletonRows/>:
        instruments.error?<ErrorState message={errorMessage(instruments.error)} action={<Button onClick={instruments.reload}>تلاش مجدد</Button>}/>:
        report.error?<ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/>:data&&<>
        {data.some(row=>row.basis.coverage_limited) && <p className="text-sm text-warning">پوشش گزارش محدود است. {coverage.has('branch_scope') ? 'فقط شعب مجاز در گزارش آمده‌اند. ' : ''}{coverage.has('confidential_scope') ? 'بخشی از اسناد محرمانه قابل مشاهده نیست. ' : ''}{coverage.has('missing_period') ? 'بخشی از بازه فاقد دورهٔ مالی است.' : ''}</p>}
        <SectionTabs label="گردش خزانه" sections={[
          { value: "balances", label: "مانده حساب‌ها", content: <>
            <PanelTitle>مانده و گردش دفتر به تفکیک حساب</PanelTitle>
            <Table stickyFirstColumn caption="مانده و گردش دفتر" emptyContent={<EmptyState icon={<BankIcon size={40} weight="duotone"/>} title="حسابی ثبت نشده است"/>}>
            <THead><tr><TH>حساب یا شخص</TH><TH>گردش بدهکار</TH><TH>گردش بستانکار</TH><TH>ماندهٔ بدهکار</TH><TH>ماندهٔ بستانکار</TH></tr></THead>
            <tbody>{data.map(row=><TR key={row.instrument_id}><TD>{instrumentName(row.instrument_id)}</TD><TD>{money(row.ledger_position?.debit_irr)}</TD><TD>{money(row.ledger_position?.credit_irr)}</TD><TD>{money(row.ledger_position?.closing_debit_irr)}</TD><TD>{money(row.ledger_position?.closing_credit_irr)}</TD></TR>)}</tbody>
            </Table>
          </> },
          { value: "transactions", label: "گردش حساب‌ها", content: <>
            <PanelTitle>گردش ثبت‌شده حساب‌ها</PanelTitle>
            <Table stickyFirstColumn caption="گردش ثبت‌شده حساب‌ها" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<BankIcon size={40} weight="duotone"/>} title="گردشی در بازهٔ انتخابی ثبت نشده است"/>}>
            <THead><tr><TH>حساب یا شخص</TH><TH>سند</TH><TH>تاریخ</TH><TH>شعبه</TH><TH>شرح</TH><TH>بدهکار</TH><TH>بستانکار</TH></tr></THead>
            <tbody>{data.flatMap(instrument=>instrument.rows.map(row=><TR key={`${instrument.instrument_id}:${row.journal_id}:${row.position}`}>
            <TD>{instrumentName(instrument.instrument_id)}</TD>
            <TD>{can('journals','view') ? <TableDataLink href={`/companies/${id}/journals/${row.journal_id}`}>{row.number}</TableDataLink> : row.number}</TD>
            <TD>{formatDate(row.document_date)}</TD><TD>{row.branch_id?branches.data?.find(branch=>branch.id===row.branch_id)?.name??row.branch_id:'—'}</TD><TD>{row.description}</TD><TD>{row.side==='debit'?formatOrderAmount(row.amount_irr):'—'}</TD><TD>{row.side==='credit'?formatOrderAmount(row.amount_irr):'—'}</TD>
            </TR>))}</tbody>
            </Table>
          </> }
        ]}/>
      </>}</TabContent>
    </Panel>
  </>;
}
