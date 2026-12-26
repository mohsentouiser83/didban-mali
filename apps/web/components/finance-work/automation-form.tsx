'use client';

import { useRef, useState } from 'react';
import { Button, ButtonLink, type ButtonVariant } from '@/components/ui/button';
import type { RowAction } from '@/components/ui/row-actions';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { AmountField } from '@/components/ui/amount-field';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFinanceWorkMembers } from '@/hooks/use-finance-work-members';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { financeWorkApi, automationApi, type AutomationDefinition, type AutomationRule, type FinanceAction, type WorkCase } from '@/lib/api/finance-work';
import { journalsApi, type Journal } from '@/lib/api/journals';
import { stageTwoApi, type OpenItem } from '@/lib/api/stage-two';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, formatDateTime } from '@/lib/format';
import { journalDateInput, journalDateToIso, latinDigits } from '@/lib/journal-format';
import { tehranScheduleIso } from '@/lib/report-delivery-format';
import { automationLabels, workAmount, workKindLabels } from '@/lib/finance-work-format';

export type AutomationContext =
  | { kind: 'journal'; journal: Journal }
  | { kind: 'case'; record: WorkCase }
  | { kind: 'invoice'; invoice: OpenItem; direction: 'receipt' | 'payment' };
type ActionKind = Exclude<FinanceAction['action'], 'report_delivery'>;
type TierInput = { key: string; member: string; minimum: string };

export function automationChoices(context: AutomationContext | undefined, can: (module: string, action: string) => boolean): ActionKind[] {
  const choices: ActionKind[] = [];
  if ((!context || context.kind === 'journal' && context.journal.status === 'posted' && !context.journal.reverses_id) && can('journals','create') && can('journals','view')) choices.push('journal_draft');
  if ((!context || context.kind === 'journal' && context.journal.status === 'draft' && context.journal.kind === 'manual') && can('journals','view')) choices.push('journal_approval_routing');
  if (!context || context.kind === 'case') {
    choices.push('case_reminder');
    if (can('reports','edit')) choices.push('case_assignment');
  }
  if ((!context || context.kind === 'invoice' && context.direction === 'receipt') && can('settlements','view') && can('sales','view') && can('counterparties','view')) choices.push('collection_reminder');
  if ((!context || context.kind === 'invoice' && context.direction === 'payment') && can('settlements','view') && can('purchasing','view') && can('counterparties','view')) choices.push('payment_reminder');
  return choices;
}

export function AutomationForm({ context, onClose, onSaved }: { context?: AutomationContext; onClose: () => void; onSaved: (rule: AutomationRule) => void }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const members = useFinanceWorkMembers();
  const options = automationChoices(context, can);
  const [kind, setKind] = useState<ActionKind>(options[0] ?? 'case_reminder');
  const [chosen,setChosen]=useState(options.length===1);
  const [date, setDate] = useState(journalDateInput);
  const [time, setTime] = useState('09:00');
  const [repeat, setRepeat] = useState('once');
  const [days, setDays] = useState('30');
  const [search, setSearch] = useState('');
  const [sourceId, setSourceId] = useState(context?.kind === 'journal' ? context.journal.id : context?.kind === 'case' ? context.record.id : context?.kind === 'invoice' ? context.invoice.invoice_id : '');
  const [owner, setOwner] = useState(context?.kind === 'case' ? context.record.current.owner_membership_id : members.self);
  const [minimum, setMinimum] = useState('0');
  const [reviewDue, setReviewDue] = useState(journalDateInput);
  const [tiers, setTiers] = useState<TierInput[]>([{ key: 'first', member: '', minimum: '0' }]);
  const [review, setReview] = useState<AutomationDefinition>();
  const form = useFormSubmit('automation', { first_run_at: 'date', interval_days: 'interval', owner_membership_id: 'owner' });
  const request = useRef<{ body: string; key: string } | null>(null);
  const toast = useToast();

  const journalAction = kind === 'journal_draft' || kind === 'journal_approval_routing';
  const caseAction = kind === 'case_reminder' || kind === 'case_assignment';
  const invoiceAction = kind === 'collection_reminder' || kind === 'payment_reminder';
  const direction = kind === 'collection_reminder' ? 'receipt' : 'payment';
  const today = journalDateToIso(journalDateInput())!;
  const journals = useResource(!context && journalAction ? `automation-journals:${id}:${kind}:${search}` : null, (signal) => journalsApi.list(id, { status: kind === 'journal_draft' ? 'posted' : 'draft', search, offset: 0, limit: 100 }, signal));
  const cases = useResource(!context && caseAction ? `automation-cases:${id}` : null, (signal) => financeWorkApi.list(id, { limit: 100 }, signal));
  const invoices = useResource(!context && invoiceAction ? `automation-invoices:${id}:${direction}:${today}` : null, (signal) => stageTwoApi.openItems(id, direction, new URLSearchParams({ as_of: today }), signal));
  const journal = context?.kind === 'journal' ? context.journal : journals.data?.find(row => row.id === sourceId);
  const workCase = context?.kind === 'case' ? context.record : cases.data?.find(row => row.id === sourceId);
  const invoice = context?.kind === 'invoice' ? context.invoice : invoices.data?.find(row => row.invoice_id === sourceId);
  const loading = journals.loading || cases.loading || invoices.loading;
  const loadError = journals.error || cases.error || invoices.error;
  const ownerOptions = [...members.options, ...(owner && !members.options.some(row => row.value === owner) ? [{ value: owner, label: 'مسئول کنونی' }] : [])];
  const journalLabel = (row: Journal) => `${row.number ?? row.provisional_number} · ${row.description || formatDate(row.document_date)}`;
  const sourceLabel = journalAction && journal ? journalLabel(journal) : caseAction && workCase ? workKindLabels[workCase.evidence.source.kind] : invoiceAction && invoice ? `${invoice.counterparty_name} · ${invoice.invoice_reference}` : '';
  const sourceOptions = journalAction ? (journals.data ?? []).filter(row => kind === 'journal_draft' ? !row.reverses_id : row.kind === 'manual').map(row => ({ value: row.id, label: journalLabel(row) })) :
    caseAction ? (cases.data ?? []).filter(row => row.current.status !== 'resolved').map(row => ({ value: row.id, label: `${workKindLabels[row.evidence.source.kind]} · ${row.current.note}` })) :
      (invoices.data ?? []).filter(row => row.open_irr !== '0').map(row => ({ value: row.invoice_id, label: `${row.counterparty_name} · ${row.invoice_reference} · ${workAmount(row.open_irr)}` }));


  function changeKind(value: ActionKind) {
    setKind(value); setReview(undefined); setSearch('');
    if (!context) setSourceId('');
    if (value === 'journal_approval_routing') setRepeat('once');
  }
  function updateTier(key: string, values: Partial<TierInput>) {
    setTiers(previous => previous.map(row => row.key === key ? { ...row, ...values } : row));
  }
  function prepare() {
    const errors: Record<string,string> = {};
    const first = tehranScheduleIso(date, time);
    if (!first) errors.date = 'تاریخ و ساعت معتبر تهران وارد کنید.';
    const interval = repeat === 'repeat' && kind !== 'journal_approval_routing' ? Number(latinDigits(days)) : null;
    if (interval !== null && (!Number.isInteger(interval) || interval < 1 || interval > 365)) errors.interval = 'فاصلهٔ تکرار از ۱ تا ۳۶۵ روز است.';
    if (!sourceId || !sourceLabel) errors.source = 'منبع معتبر را انتخاب کنید.';
    if (kind === 'case_assignment' || invoiceAction) {
      if (!owner) errors.owner = 'مسئول را انتخاب کنید.';
    }
    let action: FinanceAction | undefined;
    if (kind === 'journal_draft' && journal) action = { action: kind, source_journal_id: journal.id };
    if (kind === 'case_reminder' && workCase) action = { action: kind, case_id: workCase.id };
    if (kind === 'case_assignment' && workCase) {
      if (!/^\d{1,38}$/.test(minimum)) errors.minimum = 'حداقل مبلغ معتبر وارد کنید.';
      action = { action: kind, case_id: workCase.id, owner_membership_id: owner, minimum_impact_irr: minimum };
    }
    if (invoiceAction && invoice) action = { action: kind as 'collection_reminder' | 'payment_reminder', invoice_id: invoice.invoice_id, owner_membership_id: owner };
    if (kind === 'journal_approval_routing' && journal) {
      const due = journalDateToIso(reviewDue);
      if (!due) errors.review_due = 'مهلت بررسی معتبر وارد کنید.';
      const valid = tiers.every(row => members.members.some(member => member.id === row.member && member.active) && /^\d{1,38}$/.test(row.minimum));
      if (!valid || new Set(tiers.map(row => BigInt(/^\d+$/.test(row.minimum) ? row.minimum : '0').toString())).size !== tiers.length) errors.tiers = 'برای هر سطح مبلغ متمایز و تأیید‌کننده انتخاب کنید.';
      if (valid && due) action = { action: kind, journal_id: journal.id, version: journal.version, digest: journal.digest, review_due_on: due,
        tiers: tiers.map(row => ({ minimum_debit_irr: BigInt(row.minimum).toString(), approver_membership_id: row.member })) };
    }
    if (Object.keys(errors).length || !action || !first) { form.reject(errors); return; }
    const body = { first_run_at: first, interval_days: interval, action };
    const token = JSON.stringify(body);
    if (request.current?.body !== token) request.current = { body: token, key: crypto.randomUUID() };
    setReview({ ...body, request_key: request.current.key });
  }
  async function save() {
    if (!review) return;
    const saved = await form.submit(() => automationApi.create(id, review));
    if (saved) { toast.success('قاعدهٔ خودکار ثبت شد.'); onSaved(saved); }
  }

  return <Dialog open title={chosen?automationLabels[kind]:"برنامهٔ خودکارسازی"} size="lg" onClose={() => { if (!form.busy) onClose(); }}
    footer={!chosen ? undefined : review ? <><Button variant="secondary" disabled={form.busy} onClick={() => { setReview(undefined); form.clearErrors(); }}>ویرایش برنامه</Button><Button busy={form.busy} onClick={() => void save()}>تأیید و ثبت برنامه</Button></> :
      <Button disabled={!options.length || loading || !!loadError} onClick={prepare}>بازبینی برنامه</Button>}>
    {!chosen ? <div className="grid gap-2 sm:grid-cols-2">{options.map(value=><Button key={value} variant="secondary" onClick={()=>{changeKind(value);setChosen(true);}}>{automationLabels[value]}</Button>)}</div> : review ? <div className="space-y-4">
      <dl className="grid gap-3 text-sm sm:grid-cols-2"><div><dt className="text-muted">اقدام</dt><dd>{automationLabels[review.action.action]}</dd></div><div><dt className="text-muted">منبع</dt><dd>{sourceLabel}</dd></div><div><dt className="text-muted">نخستین اجرا</dt><dd>{formatDateTime(review.first_run_at)}</dd></div><div><dt className="text-muted">تکرار</dt><dd>{review.interval_days ? `هر ${review.interval_days.toLocaleString('fa-IR')} روز` : 'یک‌بار'}</dd></div></dl>
      {review.action.action === 'journal_approval_routing' && <><p className="text-sm">نسخهٔ {review.action.version.toLocaleString('fa-IR')} · مهلت {formatDate(review.action.review_due_on)}</p><p className="text-xs wrap-anywhere"><bdi>{review.action.digest}</bdi></p>
        <ul className="space-y-1 text-sm">{review.action.tiers.map(row => <li key={row.minimum_debit_irr}>{workAmount(row.minimum_debit_irr)} و بیشتر · {members.ownerName(row.approver_membership_id)}</li>)}</ul></>}
      {'owner_membership_id' in review.action && <p className="text-sm">مسئول: {members.ownerName(review.action.owner_membership_id)}</p>}
      {review.action.action === 'case_assignment' && <p className="text-sm">حداقل اثر مالی: {workAmount(review.action.minimum_impact_irr)}</p>}
      {review.action.action === 'journal_draft' && <p className="text-sm">در هر اجرا یک پیش‌نویس سند برای بازبینی ایجاد می‌شود.</p>}
      <FormMessage>{form.formError ?? Object.values(form.fieldErrors)[0]}</FormMessage>
    </div> : <div className="space-y-4">
      {options.length>1&&<Button variant="ghost" onClick={()=>setChosen(false)}>تغییر اقدام</Button>}
      {!context && journalAction && <TextField id="automation-journal-search" label="جست‌وجوی سند" value={search} onChange={(e) => { setSearch(e.target.value); setSourceId(''); }}/>}
      {loading ? <SkeletonRows rows={2}/> : loadError ? <ErrorState message={errorMessage(loadError)} action={<Button onClick={() => { journals.reload(); cases.reload(); invoices.reload(); }}>تلاش مجدد</Button>}/> :
        context ? <div className="rounded-control border border-border bg-surface p-3 text-sm"><p className="text-muted">منبع</p><p>{sourceLabel}</p></div> :
        <SelectField id="automation-source" label="منبع" required placeholder="انتخاب منبع" value={sourceId} error={form.fieldErrors.source} onChange={(e) => setSourceId(e.target.value)}
          options={sourceOptions}/>}
      {!context && !loading && !loadError && !sourceOptions.length && <p className="text-sm text-muted">منبع واجد شرایطی در دسترس نیست.</p>}
      {journal && <p className="text-sm text-muted">جمع بدهکار {workAmount(journal.total_debit_irr)} · نسخهٔ {journal.version.toLocaleString('fa-IR')}</p>}
      {workCase && <p className="text-sm text-muted">اثر مورد انتظار {workAmount(workCase.evidence.expected_irr)} · {workCase.current.note}</p>}
      {invoice && <p className="text-sm text-muted">ماندهٔ باز {workAmount(invoice.open_irr)} · سررسید {invoice.due_date ? formatDate(invoice.due_date) : 'نامشخص'}</p>}
      {(kind === 'case_assignment' || invoiceAction) && <SelectField id="automation-owner" label="مسئول" required placeholder="انتخاب عضو" value={owner} options={ownerOptions} onChange={(e) => setOwner(e.target.value)} error={form.fieldErrors.owner}/>}
      {kind === 'case_assignment' && <AmountField id="automation-minimum" label="حداقل اثر مالی (ریال)" required value={minimum} onValueChange={setMinimum} error={form.fieldErrors.minimum}/>}
      {kind === 'journal_approval_routing' && <>
        <TextField id="automation-review_due" label="مهلت بررسی سند (شمسی)" calendar required ltr value={reviewDue} onChange={(e) => setReviewDue(e.target.value)} error={form.fieldErrors.review_due}/>
        <div className="space-y-3"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-medium">سطوح ارجاع بر اساس جمع بدهکار</h3><Button variant="secondary" disabled={tiers.length >= 20} onClick={() => setTiers(previous => [...previous, { key: crypto.randomUUID(), member: '', minimum: '' }])}>افزودن سطح</Button></div><p className="text-sm text-muted">نقش و مجوز‌های تأیید و ثبت قطعی عضو در زمان اجرا بررسی می‌شود.</p>
        {tiers.map((row, index) => <fieldset key={row.key} className="space-y-2 rounded-control border border-border p-3"><legend className="px-1 text-sm">سطح {(index + 1).toLocaleString('fa-IR')}</legend>
          <AmountField id={`automation-tier-minimum-${row.key}`} label="حداقل مبلغ (ریال)" required value={row.minimum} onValueChange={(minimum) => updateTier(row.key, { minimum })}/>
          <SelectField id={`automation-tier-member-${row.key}`} label="تأیید‌کننده و نقش" required placeholder="انتخاب عضو" value={row.member} options={members.options} onChange={(e) => updateTier(row.key, { member: e.target.value })}/>
          {tiers.length > 1 && <Button variant="secondary" onClick={() => setTiers(previous => previous.filter(item => item.key !== row.key))}>حذف سطح</Button>}
        </fieldset>)}

        <FormMessage>{form.fieldErrors.tiers}</FormMessage></div>
      </>}
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField id="automation-date" label="تاریخ نخستین اجرا (شمسی)" calendar ltr required value={date} onChange={(e) => setDate(e.target.value)} error={form.fieldErrors.date}/>
        <TextField id="automation-time" label="ساعت تهران" ltr required value={time} onChange={(e) => setTime(e.target.value)} error={form.fieldErrors.time}/>
      </div>
      {kind !== 'journal_approval_routing' && <SelectField id="automation-repeat" label="تکرار" value={repeat} options={[{ value: 'once', label: 'یک‌بار' }, { value: 'repeat', label: 'دوره‌ای' }]} onChange={(e) => setRepeat(e.target.value)}/>}
      {repeat === 'repeat' && kind !== 'journal_approval_routing' && <TextField id="automation-interval" label="فاصلهٔ اجرا (روز)" ltr inputMode="numeric" required value={days} onChange={(e) => setDays(e.target.value)} error={form.fieldErrors.interval}/>}
      {!!members.error && <FormMessage tone="warning">{errorMessage(members.error)}</FormMessage>}
      <FormMessage>{form.formError}</FormMessage>
    </div>}
  </Dialog>;
}

export function useAutomationActions(context?: AutomationContext) {
  const { company, can } = useCompany();
  const [open, setOpen] = useState(false);
  const [saved, setSaved] = useState<AutomationRule>();
  const permitted = !!context && can('reports', 'create') && automationChoices(context, can).length > 0;
  const actions: RowAction[] = permitted ? [
    { id: 'automation', label: 'خودکارسازی', onSelect: () => setOpen(true) },
    ...(saved ? [{ id: 'automation-view', label: 'مشاهدهٔ برنامه', href: `/companies/${company.company_id}/finance-work/automation?rule=${saved.id}` }] : []),
  ] : [];
  const dialog = <DialogPresence>{permitted && open && context && <AutomationForm context={context} onClose={() => setOpen(false)}
    onSaved={(rule) => { setOpen(false); setSaved(rule); }} />}</DialogPresence>;
  return { actions, dialog };
}

export function AutomationAction({ context, variant = 'secondary', icon }: {
  context: AutomationContext;
  variant?: ButtonVariant;
  icon?: React.ReactNode;
}) {
  const { actions, dialog } = useAutomationActions(context);
  return <>{actions.map(action => action.href ? <ButtonLink key={action.id} variant="ghost" href={action.href}>{action.label}</ButtonLink>
    : <Button key={action.id} variant={variant} icon={icon} onClick={action.onSelect}>{action.label}</Button>)}{dialog}</>;
}
