import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { payrollApi, type AnnualRules } from '@/lib/api/payroll';
import { latinDigits } from '@/lib/journal-format';
import { rialValid } from './payroll-shared';
import { numberLabel } from './work-entry';

export function AnnualRulesDialog({ year, prior, onSaved, onClose }: {
  year: number; prior: AnnualRules | null; onSaved: (rules: AnnualRules) => void; onClose: () => void;
}) {
  const { company } = useCompany();
  const form = useFormSubmit('annual');
  const [values, setValues] = useState({
    minimum_daily_irr: prior?.minimum_daily_irr ?? '',
    annual_leave_days: String(prior?.annual_leave_days ?? ''),
    severance_days: String(prior?.severance_days ?? 30),
    overtime_bps: String((prior?.overtime_bps ?? 14000) / 100),
    include_fixed_benefits: prior?.include_fixed_benefits ? 'yes' : 'no',
    evidence: prior?.evidence ?? '',
  });
  function change(field: keyof typeof values, value: string) {
    setValues(current => ({ ...current, [field]: value }));
    form.clearFieldErrors([field]);
  }
  async function save() {
    const errors: Record<string, string> = {};
    if (!rialValid(values.minimum_daily_irr) || BigInt(values.minimum_daily_irr) === 0n) {
      errors.minimum_daily_irr = 'حداقل مزد روزانه را به ریال وارد کنید.';
    }
    const leave = latinDigits(values.annual_leave_days);
    const severance = latinDigits(values.severance_days);
    if (!/^\d{1,3}$/.test(leave) || Number(leave) > 366) errors.annual_leave_days = 'از ۰ تا ۳۶۶ روز وارد کنید.';
    if (!/^\d{1,3}$/.test(severance) || Number(severance) < 1 || Number(severance) > 366) {
      errors.severance_days = 'از ۱ تا ۳۶۶ روز وارد کنید.';
    }
    const rate = latinDigits(values.overtime_bps).replace('٫', '.');
    const [whole, fraction = ''] = rate.split('.');
    const bps = Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
    if (!/^\d{1,4}(\.\d{1,2})?$/.test(rate) || bps < 14000 || bps > 100000) {
      errors.overtime_bps = 'درصد بین ۱۴۰ و ۱۰۰۰ با حداکثر دو رقم اعشار وارد کنید.';
    }
    if (!values.evidence.trim()) errors.evidence = 'مدرک تنظیمات سالانه را وارد کنید.';
    if (Object.keys(errors).length) return form.reject(errors);
    const saved = await form.submit(() => payrollApi.saveAnnualRules(company.company_id, year, {
      ...values, version: prior?.version ?? 0, annual_leave_days: Number(leave),
      severance_days: Number(severance), overtime_bps: bps,
      include_fixed_benefits: values.include_fixed_benefits === 'yes',
    }));
    if (saved) onSaved(saved);
  }
  return <Dialog open title={`تنظیمات حقوق شرکت در سال مالی ${numberLabel(year)}`}
    onClose={() => { if (!form.busy) onClose(); }}
    footer={<Button busy={form.busy} onClick={save}>ذخیره تنظیمات</Button>}>
    <div className="grid gap-3 sm:grid-cols-2">
      <AmountField id="annual-minimum_daily_irr" label="حداقل مزد روزانه (ریال)" required
        value={values.minimum_daily_irr} error={form.fieldErrors.minimum_daily_irr}
        onValueChange={value => change('minimum_daily_irr', value)}/>
      <TextField id="annual-annual_leave_days" label="مرخصی استحقاقی سالانه (روز)" required ltr inputMode="numeric"
        value={values.annual_leave_days} error={form.fieldErrors.annual_leave_days}
        onChange={event => change('annual_leave_days', event.target.value)}/>
      <TextField id="annual-severance_days" label="سنوات برای یک سال (روز مزد)" required ltr inputMode="numeric"
        value={values.severance_days} error={form.fieldErrors.severance_days}
        onChange={event => change('severance_days', event.target.value)}/>
      <TextField id="annual-overtime_bps" label="ضریب اضافه‌کاری (درصد)" required ltr inputMode="decimal"
        value={values.overtime_bps} error={form.fieldErrors.overtime_bps}
        onChange={event => change('overtime_bps', event.target.value)}/>
      <div className="sm:col-span-2">
        <SelectField id="annual-include_fixed_benefits" label="مبنای عیدی، سنوات و بازخرید مرخصی"
          value={values.include_fixed_benefits} onChange={event => change('include_fixed_benefits', event.target.value)}
          options={[{ value: 'no', label: 'مزد پایه' }, { value: 'yes', label: 'مزد پایه و مزایای ثابت' }]}/>
      </div>
      <div className="sm:col-span-2">
        <TextAreaField id="annual-evidence" label="مدرک نرخ‌ها و قواعد سال" required maxLength={240}
          value={values.evidence} error={form.fieldErrors.evidence}
          onChange={event => change('evidence', event.target.value)}/>
      </div>
    </div>
    <FormMessage>{form.formError}</FormMessage>
  </Dialog>;
}
