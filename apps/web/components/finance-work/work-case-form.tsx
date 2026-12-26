'use client';
import { detailIcon } from '@/components/ui/detail';

import { useRef, useState } from 'react';
import { Button, ButtonLink, type ButtonVariant } from '@/components/ui/button';
import type { RowAction } from '@/components/ui/row-actions';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { DetailField, FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { AmountField } from '@/components/ui/amount-field';
import { SkeletonRows, ErrorState } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useFinanceWorkMembers } from '@/hooks/use-finance-work-members';
import { financeWorkApi, type WorkCase, type WorkEvidence, type WorkSource, type WorkStatus } from '@/lib/api/finance-work';
import { workKindLabels, workBasisLabels, workStatusLabels, workAmount } from '@/lib/finance-work-format';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

export function WorkEvidenceSummary({ evidence }: { evidence: WorkEvidence }) {
  return <dl className="grid gap-3 rounded-control border border-border bg-surface p-3 text-sm sm:grid-cols-2">
    <DetailField label="منبع کار" icon={detailIcon('source')}><span className="font-medium">{workKindLabels[evidence.source.kind]}</span></DetailField>
    <DetailField label="اثر مورد انتظار" icon={detailIcon('amount')}><span className="font-medium">{workAmount(evidence.expected_irr)}</span></DetailField>
    <DetailField label="مبنای مالی" icon={detailIcon('evidence')}>{workBasisLabels[evidence.financial_basis] ?? evidence.financial_basis}</DetailField>
    {evidence.source.as_of && <DetailField label="تاریخ مبنا" icon={detailIcon('date')}>{formatDate(evidence.source.as_of)}</DetailField>}
  </dl>;
}

export function WorkCaseForm({ source, record, onClose, onSaved, onRefresh }: { source?: WorkSource; record?: WorkCase; onClose: () => void; onSaved: (record: WorkCase) => void; onRefresh?: () => void }) {
  const { company } = useCompany();
  const id = company.company_id;
  const members = useFinanceWorkMembers();
  const preview = useResource(!record && source ? `work-preview:${id}:${JSON.stringify(source)}` : null,
    (signal) => financeWorkApi.preview(id, source!, signal));
  const evidence = record?.evidence ?? preview.data;
  const [owner, setOwner] = useState(record?.current.owner_membership_id ?? members.self);
  const [date, setDate] = useState(() => record ? journalDateInput(record.current.due_on) : journalDateInput());
  const [status, setStatus] = useState<WorkStatus>(record?.current.status ?? 'open');
  const [note, setNote] = useState(record?.current.note ?? '');
  const [observed, setObserved] = useState(record?.current.observed_irr ?? '');
  const form = useFormSubmit('finance-case');
  const request = useRef<{ body: string; key: string } | null>(null);
  const toast = useToast();
  const options = [...members.options, ...(owner && !members.options.some((option) => option.value === owner) ? [{ value: owner, label: 'مسئول کنونی' }] : [])];
  const manualAmount = evidence?.expected_irr !== null && evidence?.source.kind !== 'bank_difference';

  async function save() {
    const due = journalDateToIso(date);
    const errors: Record<string, string> = {};
    if (!owner) errors.owner_membership_id = 'مسئول را انتخاب کنید.';
    if (!due) errors.due_on = 'تاریخ معتبر وارد کنید.';
    if (!note.trim()) errors.note = 'شرح کار یا نتیجه را وارد کنید.';
    if (record && status === 'resolved' && manualAmount && observed && !/^-?\d{1,38}$/.test(observed)) errors.observed_irr = 'مبلغ ریالی معتبر وارد کنید.';
    if (Object.keys(errors).length) { form.reject(errors); return; }
    const assignment = { owner_membership_id: owner, due_on: due!, note: note.trim() };
    if (!record && source && evidence) {
      const body = { ...assignment, source, reviewed_source_version: evidence.source_version };
      const token = JSON.stringify(body);
      if (request.current?.body !== token) request.current = { body: token, key: crypto.randomUUID() };
      const created = await form.submit(() => financeWorkApi.create(id, { ...body, request_key: request.current!.key }));
      if (created) { toast.success('کار مالی ثبت شد.'); onSaved(created); }
    } else if (record) {
      const updated = await form.submit(() => financeWorkApi.update(id, record, { ...assignment, status, observed_irr: status === 'resolved' && manualAmount ? observed || null : null }));
      if (updated) { toast.success('نتیجهٔ رسیدگی ثبت شد.'); onSaved(updated); }
    }
  }

  return <Dialog open title={record ? 'بازبینی کار مالی' : 'ثبت کار مالی'} onClose={() => { if (!form.busy) onClose(); }}
    footer={<><Button variant="secondary" disabled={form.busy} onClick={onClose}>بستن</Button><Button busy={form.busy} disabled={!evidence || preview.loading} onClick={() => void save()}>{record ? 'ذخیرهٔ رسیدگی' : 'ایجاد کار'}</Button></>}>
    <div className="space-y-4">
      {preview.loading && !evidence ? <SkeletonRows rows={2}/> : preview.error ? <ErrorState message={errorMessage(preview.error)} action={<Button variant="secondary" onClick={preview.reload}>تلاش مجدد</Button>}/> : evidence && <WorkEvidenceSummary evidence={evidence}/>}
      {!!members.error && <FormMessage tone="warning">{errorMessage(members.error)}</FormMessage>}
      <SelectField id="finance-case-owner_membership_id" required placeholder="انتخاب مسئول" label="مسئول رسیدگی" options={options} value={owner} onChange={(e) => setOwner(e.target.value)} error={form.fieldErrors.owner_membership_id}/>
      <TextField id="finance-case-due_on" label="مهلت رسیدگی (شمسی)" calendar ltr required value={date} onChange={(e) => setDate(e.target.value)} error={form.fieldErrors.due_on}/>
      {record && <SelectField id="finance-case-status" label="وضعیت" options={Object.entries(workStatusLabels).map(([value,label]) => ({ value, label }))} value={status} onChange={(e) => setStatus(e.target.value as WorkStatus)}/>}
      <TextAreaField id="finance-case-note" label={record ? 'شرح رسیدگی و نتیجه' : 'شرح اقدام مورد نیاز'} required maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} error={form.fieldErrors.note}/>
      {record && status === 'resolved' && manualAmount && <AmountField id="finance-case-observed_irr" label="اثر مشاهده‌شده (ریال)" hint="فقط مبلغ اندازه‌گیری‌شده بر مبنای مالی همین کار را وارد کنید." value={observed} onValueChange={setObserved} error={form.fieldErrors.observed_irr}/>}
      {record && status === 'resolved' && evidence?.source.kind === 'bank_difference' && <p className="text-sm text-muted">ماندهٔ مشاهده‌شده از وضعیت تراکنش بانکی خوانده می‌شود.</p>}
      <FormMessage>{form.formError ?? form.fieldErrors.version ?? form.fieldErrors.reviewed_source_version}</FormMessage>
      {!record && form.formError && <Button variant="secondary" busy={preview.loading} onClick={() => { preview.reload(); form.clearErrors(); }}>بازخوانی مدرک</Button>}
      {record && onRefresh && (form.formError || form.fieldErrors.version) && <Button variant="secondary" onClick={onRefresh}>بازخوانی نسخهٔ جاری</Button>}
    </div>
  </Dialog>;
}

export function useFinanceWorkActions(source?: WorkSource, label = 'ثبت کار مالی') {
  const { company, can } = useCompany();
  const [open, setOpen] = useState(false);
  const [created, setCreated] = useState<WorkCase>();
  const permitted = !!source && can('reports', 'create');
  const actions: RowAction[] = permitted ? [
    { id: 'finance-work', label, onSelect: () => setOpen(true) },
    ...(created ? [{ id: 'finance-work-view', label: 'مشاهدهٔ کار', href: `/companies/${company.company_id}/finance-work?case=${created.id}` }] : []),
  ] : [];
  const dialog = <DialogPresence>{permitted && open && source && <WorkCaseForm source={source} onClose={() => setOpen(false)}
    onSaved={(record) => { setOpen(false); setCreated(record); }} />}</DialogPresence>;
  return { actions, dialog };
}

export function FinanceWorkAction({ source, label = 'ثبت کار مالی', variant = 'secondary', icon }: {
  source: WorkSource;
  label?: string;
  variant?: ButtonVariant;
  icon?: React.ReactNode;
}) {
  const { actions, dialog } = useFinanceWorkActions(source, label);
  return <>{actions.map(action => action.href ? <ButtonLink key={action.id} variant="ghost" href={action.href}>{action.label}</ButtonLink>
    : <Button key={action.id} variant={variant} icon={icon} onClick={action.onSelect}>{action.label}</Button>)}{dialog}</>;
}
