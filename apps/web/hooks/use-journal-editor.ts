'use client';

import { useState } from 'react';

import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import type { ChartAccount } from '@/lib/api/chart';
import type { DisplayUnit } from '@/lib/api/company';
import type { Journal, JournalLineInput, JournalSide } from '@/lib/api/journals';
import { journalAmountIsValid, journalDateInput, journalDateToIso, journalTotals, normalizeAmount } from '@/lib/journal-format';

type Line = JournalLineInput & { key: number; opening_branch_id?: string };
type EditorKind = 'manual' | 'opening' | 'closing' | 'template';
const blankLine = (key: number, side: JournalSide, unit: Line['unit']): Line =>
  ({ key, account_id: '', side, amount: '', unit });

function lineErrors(line: Line, accounts: ChartAccount[]) {
  const errors: FieldErrors = {};
  const prefix = `lines.${line.key}`;
  const account = accounts.find(({ id }) => id === line.account_id);
  if (!line.account_id) errors[`${prefix}.account_id`] = 'حساب معین را انتخاب کنید.';
  if (!line.amount) {
    errors[`${prefix}.amount`] = 'مبلغ را در یکی از دو ستون بدهکار یا بستانکار وارد کنید.';
  } else if (!journalAmountIsValid(line.amount, line.unit)) {
    errors[`${prefix}.amount`] = line.unit === 'toman'
      ? 'مبلغ مثبت تومانی با حداکثر یک رقم اعشار وارد کنید.'
      : 'مبلغ مثبت ریالی را بدون اعشار وارد کنید.';
  }
  if (account?.detail1?.required && !line.detail1_id) errors[`${prefix}.detail1_id`] = 'تفصیلی اول را انتخاب کنید.';
  if (account?.detail2?.required && !line.detail2_id) errors[`${prefix}.detail2_id`] = 'تفصیلی دوم را انتخاب کنید.';
  return errors;
}

export function useJournalEditor(journal: Journal | undefined, unit: DisplayUnit, correction: boolean, initialKind: EditorKind = "manual", initialDate?: string, startWithoutLines = false) {
  const editingCorrection = journal?.kind === 'reversal';
  const fallbackUnit = unit === 'IRT' ? 'toman' : 'rial';
  const initialLines = editingCorrection ? journal.replacement?.lines : journal?.lines;
  const [lines, setLines] = useState<Line[]>(() => initialLines?.length
    ? initialLines.map((line, index) => ({ ...line, key: index }))
    : startWithoutLines ? [] : [blankLine(0, 'debit', fallbackUnit), blankLine(1, 'credit', fallbackUnit)]);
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
  const [withReplacement, setWithReplacement] = useState(editingCorrection ? Boolean(journal.replacement) : true);
  const fieldMap: Record<string, string> = {};
  lines.forEach(({ key }, index) => {
    for (const field of ['account_id', 'side', 'amount', 'unit', 'detail1_id', 'detail2_id', 'project_id', 'cost_center_id', 'sales_channel_id', 'description']) {
      const target = `lines.${key}.${field}`;
      fieldMap[`lines.${index}.${field}`] = target;
      fieldMap[`replacement.lines.${index}.${field}`] = target;
    }
  });
  fieldMap['replacement.description'] = 'description';
  for (const field of ['source_reference','basis','reason','covered_from','covered_through','source_journal_id','source_version','source_position']) {
    fieldMap[`adjustment.${field}`] = field;
  }
  const form = useFormSubmit('journal', fieldMap);
  const totals = journalTotals(lines);

  function addLine() {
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
    if ('amount' in changes || 'unit' in changes || 'side' in changes) {
      fields.push('lines', `lines.${key}.amount`);
    }
    form.clearFieldErrors(fields);
    setLines((current) => current.map((line) => line.key === key ? { ...line, ...changes } : line));
  }

  function incompleteCount(accounts: ChartAccount[]) {
    return lines.filter(line => Object.keys(lineErrors(line, accounts)).length > 0).length;
  }

  function validate(accounts: ChartAccount[], selectedBranchRequired: boolean) {
    const errors: FieldErrors = {};
    const documentDate = journalDateToIso(date);
    if (!documentDate) errors.document_date = 'تاریخ شمسی معتبر را با قالب سال/ماه/روز وارد کنید.';
    if (!correction && selectedBranchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (correction && !reason.trim()) errors.reason = 'دلیل اصلاح را وارد کنید.';
    if (correction && treatment === 'current_profit_loss' && !treatmentReason.trim()) {
      errors.treatment_reason = 'دلیل ثبت در سود و زیان سال جاری را وارد کنید.';
    }

    if (kind === 'opening' && !lines.length && !startWithoutLines) errors.lines = 'حداقل یک مانده وارد کنید یا شروع با مانده صفر را انتخاب کنید.';
    const activeLines = !correction || withReplacement ? lines : [];
    for (const line of activeLines) {
      Object.assign(errors, lineErrors(line, accounts));
    }
    if (!correction && kind !== 'opening' && !Object.keys(errors).length && totals.difference !== '0') {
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
      lines: activeLines.map((line) => ({
        account_id: line.account_id,
        side: line.side,
        amount: normalizeAmount(line.amount),
        unit: line.unit,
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
    ...form, editingCorrection, lines, totals, kind, date, setDate, description, setDescription,
    reason, setReason, treatment, setTreatment, treatmentReason, setTreatmentReason, branch, setBranch, withReplacement, setWithReplacement, addLine, removeLine, changeLine, validate, incompleteCount,
  };
}

export type JournalEditor = ReturnType<typeof useJournalEditor>;
