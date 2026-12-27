import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ConfirmDialog, Dialog, DialogPresence } from '@/components/ui/dialog';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ViewTabs } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import type { useEmployeePayroll } from '@/hooks/use-employee-payroll';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import type { MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { payrollApi, type CalculationKind, type CalculationMonth, type Entitlement } from '@/lib/api/payroll';
import { formatDate, formatDateTime, formatMonthName, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { AnnualRulesDialog } from './annual-rules-dialog';
import { CalculationDialog } from './calculation-dialog';
import { PayrollPeriodFields } from './payroll-shared';
import { numberLabel } from './work-entry';
import { WorkDetails } from './work-summary';

type Props = ReturnType<typeof useEmployeePayroll> & {
  person: MasterRecord;
  active: boolean;
  onConfirmed: () => void;
};

const labels = {
  salary: 'حقوق', holiday: 'عیدی', severance: 'سنوات', leave: 'بازخرید مرخصی',
};
const kinds = (Object.keys(labels) as CalculationKind[]).map(value => ({ value, label: labels[value] }));
const periods = [{ value: 'monthly', label: 'ماهانه' }, { value: 'annual', label: 'سالانه' }];
const statuses = {
  outside: 'خارج از قرارداد', missing: 'کارکرد ثبت نشده', stale: 'نیازمند اصلاح کارکرد',
  terms: 'مبنای مزد نامشخص', rules: 'تنظیمات سالانه لازم است', posted: 'ثبت قطعی', calculated: 'محاسبه‌شده',
};

export function CalculationsPanel(props: Props) {
  const { person, active, period, canReadSlip } = props;
  const { company, can, access } = useCompany();
  const fiscal = useCompanyPeriod();
  const toast = useToast();
  const year = period.numericYear;
  const [kind, setKind] = useState<CalculationKind>(canReadSlip ? 'salary' : 'holiday');
  const [scope, setScope] = useState('monthly');
  const [settings, setSettings] = useState(false);
  const monthlySalary = kind === 'salary' && scope === 'monthly';
  const month = scope === 'monthly' ? period.month : null;
  const key = active && period.valid && can('periods', 'view') ? `${company.company_id}:${year}` : null;
  const rules = useResource(key ? `payroll-rules:${key}` : null,
    signal => payrollApi.annualRules(company.company_id, year, signal));
  const review = useResource(key && !monthlySalary ? `payroll:${key}:${person.id}:${kind}:${month}` : null,
    signal => payrollApi.calculation(company.company_id, person.id, year, kind, month, signal));
  const canEdit = can('company_settings', 'edit') && access?.branch_scope === 'all' && !fiscal.period?.is_closed;
  const canApprove = person.is_active && can('payslips', 'create') && can('payslips', 'approve');
  return <Panel className="grid gap-4">
    <PanelTitle actions={canEdit && rules.data !== undefined && !rules.loading && !rules.error &&
      <Button variant="secondary" onClick={() => setSettings(true)}>تنظیمات سالانه شرکت</Button>}>
      محاسبات سال مالی {numberLabel(year)}
    </PanelTitle>
    <ViewTabs label="نوع محاسبه" options={kinds.filter(item => canReadSlip || item.value !== 'salary')}
      value={kind} onChange={setKind}/>
    <ViewTabs label="دوره محاسبه" options={periods} value={scope} onChange={setScope}/>
    {month && <PayrollPeriodFields {...period} id="calculation-month"/>}
    {monthlySalary ? <MonthlySalary key={period.month} {...props} annualOvertime={rules.data?.overtime_bps}/> : !key ? null :
      rules.loading || review.loading ? <SkeletonRows/> :
      rules.error || review.error ? <ErrorState message={errorMessage(rules.error || review.error)}
        action={<Button onClick={() => { rules.reload(); review.reload(); }}>تلاش مجدد</Button>}/> :
      review.data && <Result key={review.data.digest} person={person.id} result={review.data}
        canApprove={canApprove} onSaved={review.setData}/>}
    {!monthlySalary && active && !can('periods', 'view') &&
      <p className="text-sm text-muted">دسترسی مشاهدهٔ دوره‌های مالی لازم است.</p>}
    <DialogPresence>{settings && rules.data !== undefined &&
      <AnnualRulesDialog year={year} prior={rules.data} onClose={() => setSettings(false)}
        onSaved={saved => {
          rules.setData(saved);
          review.reload();
          setSettings(false);
          toast.success('تنظیمات سالانه شرکت ذخیره شد.');
        }}/>}
    </DialogPresence>
  </Panel>;
}

function MonthlySalary({ person, work, slip, period, annualOvertime, onConfirmed }: Props & {annualOvertime?: number}) {
  const { can } = useCompany();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const state = work.data;
  if (work.loading || slip.loading) return <SkeletonRows/>;
  if (work.error || slip.error) return <ErrorState message={errorMessage(work.error || slip.error)}
    action={<Button onClick={() => { work.reload(); slip.reload(); }}>تلاش مجدد</Button>}/>;
  if (!state?.saved) return <p className="text-sm text-muted">ابتدا کارکرد ماهانه را ثبت کنید.</p>;
  if (state.stale) return <p className="text-sm text-danger">کارکرد ماهانه را با آخرین قرارداد و کارکرد روزانه تطبیق دهید.</p>;
  const complete = state.segments.every(row => row.wage_day_minutes !== null && row.fixed_benefits_irr !== null);
  const editable = person.is_active && !state.closed && complete && can('payslips', 'create') && can('journals', 'create');
  const record = slip.data;
  return <div className="grid gap-3">
    <PanelTitle actions={editable && <Button onClick={() => setOpen(true)}>
      {state.confirmed ? 'بازمحاسبه حقوق' : 'محاسبه حقوق'}
    </Button>}>حقوق ماهانه</PanelTitle>
    {!complete && <p className="text-sm text-danger">مزایای ثابت و دقایق مبنای مزد روزانه را در قرارداد تکمیل کنید.</p>}
    {record && state.confirmed && <div className="flex flex-wrap gap-3 text-sm">
      <Badge tone={record.journal.status === 'posted' ? 'success' : 'warning'}>
        {record.journal.status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس فیش'}
      </Badge>
      <span>ناخالص {formatOrderAmount(record.evidence.amounts.gross_irr)}</span>
      <span>خالص {formatOrderAmount(record.evidence.amounts.net_irr)}</span>
    </div>}
    <WorkDetails snapshot={state.saved}/>
    <DialogPresence>{open && <CalculationDialog work={state} person={person.id} year={period.numericYear}
      month={period.month} prior={record?.evidence.calculation?.rules} annualOvertime={annualOvertime}
      onClose={() => setOpen(false)}
      onSaved={() => {
        setOpen(false);
        work.reload();
        slip.reload();
        onConfirmed();
        toast.success('کارکرد تأیید و پیش‌نویس فیش آماده شد.');
      }}/>}</DialogPresence>
  </div>;
}

function Result({ result, person, canApprove, onSaved }: {
  result: Entitlement; person: string; canApprove: boolean; onSaved: (review: Entitlement) => void;
}) {
  const { company } = useCompany();
  const toast = useToast();
  const form = useFormSubmit('benefit');
  const [confirm, setConfirm] = useState(false);
  const [selected, setSelected] = useState<CalculationMonth | null>(null);
  const { kind, rules, details, rows, approved_at, complete, month } = result;
  const annual = month === null;
  const title = labels[kind] + (annual ? ' سالانه' : ' ماهانه');
  const amount = (value: string | null) => value === null ? '—' : formatOrderAmount(value);
  const totals = annual ? [
    [complete ? 'کل سال' : 'جمع ماه‌های دارای محاسبه', result.total_irr],
    ['جمع ماه‌های قطعی', result.approved_irr], ['مانده', result.balance_irr],
  ] : [['مبلغ محاسبه', result.total_irr]];
  async function approve() {
    const saved = await form.submit(() => payrollApi.approveCalculation(company.company_id, person, result));
    if (saved) {
      setConfirm(false);
      onSaved(saved);
      toast.success('محاسبه تأیید شد.');
    }
  }
  return <div className="grid gap-3">
    <PanelTitle actions={kind !== 'salary' && !approved_at && !result.locked && complete && canApprove &&
      <Button onClick={() => setConfirm(true)}>تأیید {title}</Button>}>{title}</PanelTitle>
    {approved_at && <p className="text-sm"><Badge tone="success">تأییدشده</Badge> {formatDateTime(approved_at)}</p>}
    {!approved_at && result.locked && <Badge>دوره بسته است</Badge>}
    {!complete && <p className="text-sm text-warning">
      {!rules ? 'تنظیمات سالانهٔ شرکت را تکمیل کنید.' : 'محاسبه ناقص است. وضعیت کارکرد دوره را بررسی کنید.'}
    </p>}
    <dl className="grid gap-3 sm:grid-cols-3">
      {totals.map(([label, value]) => <div key={label} className="rounded-control border border-border p-3">
        <dt className="text-sm text-muted">{label}</dt>
        <dd className="mt-1 break-words font-medium">{amount(value)}</dd>
      </div>)}
    </dl>
    {kind === 'salary' && <p className="text-sm text-muted">حقوق پایه، مزایا و اضافه‌کاری پیش از کسورات</p>}
    {rules && <div className="flex flex-wrap gap-x-4 gap-y-2 text-sm">
      <span>تنظیمات نسخهٔ {numberLabel(rules.version)} · {rules.evidence}</span>
      {kind === 'holiday' && <span>حداقل مزد روزانه {amount(rules.minimum_daily_irr)}</span>}
      {kind === 'severance' && <span>سنوات سالانه {numberLabel(rules.severance_days)} روز مزد</span>}
      {kind === 'leave' && <span>مرخصی سالانه {numberLabel(rules.annual_leave_days)} روز</span>}
      {kind !== 'salary' && <span>{rules.include_fixed_benefits ? 'مزد پایه و مزایای ثابت' : 'مزد پایه'}</span>}
      {complete && kind !== 'salary' && <>
        <span>روزهای با حقوق {numberLabel(details.paid_days)} از {numberLabel(result.year_days)}</span>
        <span>آخرین مزد روزانه {details.daily_wage.includes('/') ? toPersianDigits(details.daily_wage) + ' ریال' : amount(details.daily_wage)}</span>
        {kind === 'leave' && <span>مرخصی استفاده‌نشده {toPersianDigits(details.leave_days)} روز</span>}
      </>}
    </div>}
    {annual ? <Table caption={title} stickyFirstColumn>
      <THead><tr><TH>ماه</TH><TH>وضعیت</TH><TH>مبلغ ماه</TH><TH>قطعی ماه</TH></tr></THead>
      <tbody>{rows.map(row => {
        const name = formatMonthName(row.start);
        const open = row.work ? () => setSelected(row) : undefined;
        return <TR key={row.month} detail={open}>
          <TD>{open ? <TableDataButton onClick={open}>{name}</TableDataButton> : name}</TD>
          <TD>{row.approved_irr !== null && row.status === 'calculated' ? 'تأییدشده' : statuses[row.status]}</TD>
          <TD>{amount(row.amount_irr)}</TD><TD>{amount(row.approved_irr)}</TD>
        </TR>;
      })}</tbody>
    </Table> : <>
      <p className="text-sm">{statuses[rows[0].status]} · {formatDate(rows[0].start)} تا {formatDate(rows[0].end)}</p>
      {rows[0].work && <WorkDetails snapshot={rows[0].work}/>}
    </>}
    <DialogPresence>{selected?.work && <Dialog open title={formatMonthName(selected.start)} onClose={() => setSelected(null)}>
      <p className="mb-3 text-sm">کارکرد نسخهٔ {numberLabel(selected.work_version!)}</p>
      <WorkDetails snapshot={selected.work}/>
    </Dialog>}</DialogPresence>
    <DialogPresence>{confirm && <ConfirmDialog open title={`تأیید ${title}`}
      description={<><p>سال مالی {numberLabel(result.year)} {month && `· ${formatMonthName(rows[0].start)}`}</p>
        <p>مبلغ {amount(result.total_irr)}</p>
        {annual && <p>مانده پس از کسر ماه‌های قطعی {amount(result.balance_irr)}</p>}</>}
      confirmLabel="تأیید محاسبه" busy={form.busy} error={form.formError} onConfirm={approve}
      onCancel={() => { setConfirm(false); form.clearErrors(); }}/>}</DialogPresence>
  </div>;
}
