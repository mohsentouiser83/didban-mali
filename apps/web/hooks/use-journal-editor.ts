'use client';

import { useState } from 'react';

import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import type { JournalOptions } from '@/hooks/use-journal-options';
import type { DisplayUnit } from '@/lib/api/company';
import type { FxRate } from '@/lib/api/fx-rates';
import type { Journal, JournalLineInput, JournalSide } from '@/lib/api/journals';
import { journalAmountIsValid, journalDateInput, journalDateToIso, journalTotals, normalizeAmount, sumRialAmounts } from '@/lib/journal-format';
import { settlementRials } from '@/lib/settlement-amounts';
import { parseOrderDecimal } from '@/lib/trade-orders';

type Line = JournalLineInput & { key: number; opening_branch_id?: string };
type EditorKind = 'manual' | 'opening' | 'closing' | 'template';
const blankLine = (key: number, side: JournalSide, unit: Line['unit']): Line =>
  ({ key, account_id: '', side, amount: '', unit });

function lineErrors(line: Line, options: JournalOptions, branch: string, currency: string, rate: FxRate | null) {
  const errors: FieldErrors = {};
  const prefix = `lines.${line.key}`;
  const account = options.accountById.get(line.account_id);
  if (!line.account_id) errors[`${prefix}.account_id`] = 'حساب معین را انتخاب کنید.';
  else if (!account && options.accountsLoaded) errors[`${prefix}.account_id`] = 'حساب معین فعال را انتخاب کنید.';
  if (currency) {
    const original = parseOrderDecimal(line.amount_currency ?? '', true);
    if (!original || original === '0') errors[`${prefix}.amount`] = 'مبلغ ارزی مثبت با حداکثر ۱۰ رقم اعشار وارد کنید.';
    else if (rate && !line.amount) errors[`${prefix}.amount`] = 'معادل مبلغ با این نرخ باید عدد صحیح ریالی با حداکثر ۲۴ رقم باشد.';
  } else if (!line.amount) {
    errors[`${prefix}.amount`] = 'مبلغ را در یکی از دو ستون بدهکار یا بستانکار وارد کنید.';
  } else if (!journalAmountIsValid(line.amount, line.unit)) {
    errors[`${prefix}.amount`] = line.unit === 'toman'
      ? 'مبلغ مثبت تومانی با حداکثر یک رقم اعشار وارد کنید.'
      : 'مبلغ مثبت ریالی را بدون اعشار وارد کنید.';
  }
  if (account?.detail1?.required && !line.detail1_id) errors[`${prefix}.detail1_id`] = 'تفصیلی اول را انتخاب کنید.';
  if (account?.detail2?.required && !line.detail2_id) errors[`${prefix}.detail2_id`] = 'تفصیلی دوم را انتخاب کنید.';
  for (const field of ['detail1_id', 'detail2_id', 'project_id', 'cost_center_id', 'sales_channel_id'] as const) {
    if (!line[field]) continue;
    const record = options.recordById.get(line[field]);
    if (record?.branch_id && record.branch_id !== (line.opening_branch_id ?? branch)) {
      errors[`${prefix}.${field}`] = 'گزینهٔ متناسب با شعبهٔ سند را انتخاب کنید.';
    }
  }
  return errors;
}

export function useJournalEditor(journal: Journal | undefined, unit: DisplayUnit, correction: boolean, initialKind: EditorKind = "manual", initialDate?: string, startWithoutLines = false) {
  const editingCorrection = journal?.kind === 'reversal';
  const fallbackUnit = unit === 'IRT' ? 'toman' : 'rial';
  const initialLines = editingCorrection ? journal.replacement?.lines : journal?.lines;
  const [currency, setCurrency] = useState(!correction ? journal?.currency_code ?? '' : '');
  const [rate, setRate] = useState<FxRate | null>(() =>
    currency && journal?.rate_effective_date && journal.rate_version && journal.rate_irr && journal.rate_source
      ? { currency_code: currency, effective_date: journal.rate_effective_date, version: journal.rate_version,
        rate_irr: journal.rate_irr, source: journal.rate_source, source_evidence: '' }
      : null);
  const [draftLines, setLines] = useState<Line[]>(() => initialLines?.length
    ? initialLines.map((line, index) => ({ ...line, key: index }))
    : startWithoutLines ? [] : [blankLine(0, 'debit', fallbackUnit), blankLine(1, 'credit', fallbackUnit)]);
  const lines = currency ? draftLines.map(line => ({
    ...line, unit: 'rial' as const, amount: settlementRials(line.amount_currency ?? '', rate?.rate_irr ?? '') ?? '',
  })) : draftLines;
  const [nextKey, setNextKey] = useState(lines.length);
  const kind: EditorKind = journal?.kind === 'opening' || journal?.kind === 'closing' || journal?.kind === 'template' ? journal.kind : initialKind;
  const [date, setDate] = useState(() => journalDateInput(!correction || editingCorrection ? journal?.document_date ?? initialDate : undefined));
  const [description, setDescription] = useState(editingCorrection ? journal.replacement?.description ?? '' : journal?.description ?? '');
  const [reason, setReason] = useState(editingCorrection ? journal.correction_reason ?? journal.description : '');
  // D28: empty means the server default (prior period adjustments for a prior-year correction).
  const [treatment, setTreatment] = useState<'' | 'current_profit_loss'>(
    editingCorrection && journal.prior_year_treatment === 'current_profit_loss' ? 'current_profit_loss' : '');
  const [treatmentReason, setTreatmentReason] = useState(editingCorrection ? journal.treatment_reason ?? '' : '');
  const [branch, setBranch] = useState(journal?.branch_id ?? '');
  const [withReplacement, setWithReplacement] = useState(editingCorrection
    ? Boolean(journal.replacement) : !journal?.opening_from_records && !journal?.currency_code);
  const fieldMap: Record<string, string> = {};
  lines.forEach(({ key }, index) => {
    for (const field of ['account_id', 'side', 'amount', 'unit', 'detail1_id', 'detail2_id', 'project_id', 'cost_center_id', 'sales_channel_id', 'description']) {
      const target = `lines.${key}.${field}`;
      fieldMap[`lines.${index}.${field}`] = target;
      fieldMap[`replacement.lines.${index}.${field}`] = target;
    }
    fieldMap[`lines.${index}.amount_currency`] = `lines.${key}.amount`;
    fieldMap[`lines.${index}.currency_code`] = 'currency_code';
  });
  fieldMap['replacement.lines'] = 'lines';
  fieldMap['replacement.description'] = 'description';
  for (const field of ['source_reference','basis','reason','covered_from','covered_through','source_journal_id','source_version','source_position']) {
    fieldMap[`adjustment.${field}`] = field;
  }
  const form = useFormSubmit('journal', fieldMap);
  const totals = journalTotals(lines);
  const documentDate = journalDateToIso(date);

  function changeRate(next: FxRate | null) {
    setRate(next);
    form.clearFieldErrors(['rate_version', 'currency_code', 'lines', ...lines.map(line => `lines.${line.key}.amount`)]);
  }

  function changeDate(value: string) {
    setDate(value);
    const iso = journalDateToIso(value);
    if (rate && iso && rate.effective_date > iso) changeRate(null);
    form.clearFieldErrors(['document_date']);
  }

  function addLine() {
    form.clearFieldErrors(['lines']);
    setLines((current) => [...current, blankLine(nextKey, 'debit', fallbackUnit)]);
    setNextKey((value) => value + 1);
    window.setTimeout(() => document.getElementById(`journal-lines.${nextKey}.account_id`)?.focus(), 0);
  }

  function removeLine(key: number) {
    form.clearFieldErrors(['lines', ...Object.keys(form.fieldErrors).filter(field => field.startsWith(`lines.${key}.`))]);
    const index = lines.findIndex((line) => line.key === key);
    const neighbor = lines[index + 1] ?? lines[index - 1];
    setLines((current) => current.filter((line) => line.key !== key));
    window.setTimeout(() => (neighbor
      ? document.getElementById(`journal-lines.${neighbor.key}.account_id`)
      : document.getElementById('journal-lines-add'))?.focus(), 0);
  }

  function changeLine(key: number, changes: Partial<Line>) {
    const fields = Object.keys(changes).map(field => `lines.${key}.${field}`);
    if ('amount' in changes || 'amount_currency' in changes || 'unit' in changes || 'side' in changes) {
      fields.push('lines', `lines.${key}.amount`);
    }
    if ('account_id' in changes) fields.push('lines');
    form.clearFieldErrors(fields);
    setLines((current) => current.map((line) => line.key === key ? { ...line, ...changes } : line));
  }

  function incompleteCount(options: JournalOptions) {
    return lines.filter(line => !line.amount || Object.keys(lineErrors(line, options, branch, currency, rate)).length > 0).length;
  }

  function validate(options: JournalOptions, selectedBranchRequired: boolean, periods?: readonly { start_date: string; end_date: string }[]) {
    const errors: FieldErrors = {};
    if (!documentDate) errors.document_date = 'تاریخ شمسی معتبر را با قالب سال/ماه/روز وارد کنید.';
    else if (periods && !periods.some(period => period.start_date <= documentDate && documentDate <= period.end_date)) {
      errors.document_date = 'برای تاریخ سند، ابتدا دورهٔ مالی آن را تعریف کنید.';
    }
    if (!correction && selectedBranchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!correction && branch && options.branchesLoaded && !options.branches.some(row => row.id === branch)) {
      errors.branch_id = 'شعبهٔ فعال و مجاز را انتخاب کنید.';
    }
    if (correction && !reason.trim()) errors.reason = 'دلیل اصلاح را وارد کنید.';
    if (correction && treatment === 'current_profit_loss' && !treatmentReason.trim()) {
      errors.treatment_reason = 'دلیل ثبت در سود و زیان سال جاری را وارد کنید.';
    }

    if (currency && (!rate || rate.currency_code !== currency || (documentDate && rate.effective_date > documentDate))) {
      errors.rate_version = 'نسخهٔ نرخ معتبر برای تاریخ سند را انتخاب کنید.';
    }
    const activeLines = !correction || withReplacement ? lines : [];
    if (correction && journal && !editingCorrection && documentDate && documentDate < journal.document_date) {
      errors.document_date = 'تاریخ اصلاح باید در تاریخ سند اصلی یا پس از آن باشد.';
    }
    if (kind === 'opening' && !lines.length && !startWithoutLines) errors.lines = 'حداقل یک مانده وارد کنید یا شروع با مانده صفر را انتخاب کنید.';
    if ((!correction || withReplacement) && !startWithoutLines && activeLines.length < 2) errors.lines = 'حداقل دو ردیف وارد کنید.';
    for (const line of activeLines) {
      Object.assign(errors, lineErrors(line, options, branch, currency, rate));
    }
    const accountTypes = new Set(activeLines.map(line => options.accountById.get(line.account_id)?.code.startsWith('9')));
    if (accountTypes.has(true) && accountTypes.has(false)) errors.lines = 'حساب‌های انتظامی را در سند جداگانه ثبت کنید.';
    if (currency && !Object.keys(errors).length) {
      const originalTotal = sumRialAmounts(activeLines.map(line => line.amount_currency ?? ''));
      if (originalTotal && originalTotal.split('.')[0].length > 20) errors.lines = 'جمع مبالغ ارزی ردیف‌ها باید کمتر از ۱۰ به توان ۲۰ باشد.';
    }
    if (activeLines.length && kind !== 'opening' && !Object.keys(errors).length && totals.difference !== '0') {
      errors.lines = 'برای ذخیرهٔ پیش‌نویس، جمع بدهکار و بستانکار باید برابر باشد.';
    }
    if (!documentDate || Object.keys(errors).length) {
      form.reject(errors);
      return null;
    }

    return {
      document_date: documentDate,
      branch_id: branch || null,
      description: description.trim(),
      ...(currency && rate ? {
        currency_code: currency, rate_effective_date: rate.effective_date, rate_version: rate.version,
        rate_irr: rate.rate_irr, rate_source: rate.source,
      } : {}),
      lines: activeLines.map((line) => ({
        account_id: line.account_id,
        side: line.side,
        amount: normalizeAmount(line.amount),
        unit: line.unit,
        ...(currency ? { currency_code: currency, amount_currency: parseOrderDecimal(line.amount_currency ?? '', true) } : {}),
        detail1_id: line.detail1_id || null,
        detail2_id: line.detail2_id || null,
        project_id: line.project_id || null,
        cost_center_id: line.cost_center_id || null,
        sales_channel_id: line.sales_channel_id || null,
        description: line.description?.trim(),
      })),
    };
  }

  return {
    ...form, editingCorrection, lines, totals, kind, date, documentDate, changeDate, currency, setCurrency, rate, changeRate,
    description, setDescription,
    reason, setReason, treatment, setTreatment, treatmentReason, setTreatmentReason, branch, setBranch, withReplacement, setWithReplacement, addLine, removeLine, changeLine, validate, incompleteCount,
  };
}

export type JournalEditor = ReturnType<typeof useJournalEditor>;
