'use client';

import { useState } from 'react';
import { BanknoteIcon } from '@solar-icons/react/line-duotone/banknote';
import { TreasuryEntry } from './treasury-entry';
import { TreasurySummary } from './treasury-summary';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { creditInstrumentsApi, type Checkbook, type TreasuryCheck } from '@/lib/api/credit-instruments';
import type { Direction } from '@/lib/api/settlements';
import type { MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { journalDateInput, journalDateToIso, latinDigits } from '@/lib/journal-format';
import { acceptsCheckbook, positiveRial, useCreditReferences } from './credit-controls';

const validLeaf = (value: string) => /^\d+$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) > 0;

export function CheckbookCreateDialog({ account, initialBranch, onClose, onCreated }: {
  account?: MasterRecord;
  initialBranch?: string;
  onClose: () => void;
  onCreated: (record: Checkbook) => void;
}) {
  const { company: { company_id: id } } = useCompany();
  const [branch, setBranch] = useState(account?.branch_id ?? initialBranch ?? '');
  const [bank, setBank] = useState(account?.id ?? '');
  const [reference, setReference] = useState('');
  const [first, setFirst] = useState('');
  const [last, setLast] = useState('');
  const { branchOptions, branchRequired, banks, branches } = useCreditReferences(branch);
  const bankOptions = (banks.data ?? [])
    .filter(row => acceptsCheckbook(row) && (!row.branch_id || row.branch_id === branch))
    .map(row => ({ value: row.id, label: `${row.name} · ${row.code}` }));
  const { busy, reject, fieldErrors, formError, submit } = useFormSubmit('checkbook');
  const toast = useToast();

  async function save() {
    const errors: Record<string,string> = {};
    if (branchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!bank || (!account && !bankOptions.some(option => option.value === bank))) errors.bank_account_id = 'حساب بانکی را انتخاب کنید.';
    if (!reference.trim()) errors.reference = 'شناسه دسته‌چک را وارد کنید.';
    if (!validLeaf(first)) errors.first_leaf = 'شماره برگ معتبر وارد کنید.';
    if (!validLeaf(last) || Number(last) < Number(first)) errors.last_leaf = 'شماره برگ آخر باید برابر یا بزرگ‌تر از اول باشد.';
    if (Object.keys(errors).length) { reject(errors); return; }
    const result = await submit(() => creditInstrumentsApi.createCheckbook(id, { bank_account_id: bank, branch_id: branch || null, reference: reference.trim(), first_leaf: Number(first), last_leaf: Number(last) }));
    if (result) { toast.success('دسته‌چک ثبت شد.'); onCreated(result); }
  }
  return <Dialog open title="ثبت دسته‌چک" onClose={() => { if (!busy) onClose(); }} footer={<Button busy={busy} onClick={save}>ثبت دسته‌چک</Button>}>
    <div className="grid gap-4">
      <SelectField id="checkbook-branch_id" label="شعبه" required={branchRequired} placeholder="انتخاب شعبه" disabled={Boolean(account?.branch_id)}
        value={branch} options={branchOptions} onChange={event => {
          setBranch(event.target.value);
          if (!account) setBank('');
        }} error={fieldErrors.branch_id} />
      {account ? (
        <TextField id="checkbook-bank_account_id" label="حساب جاری" required readOnly value={`${account.name} · ${account.code}`} error={fieldErrors.bank_account_id} />
      ) : (
        <SelectField id="checkbook-bank_account_id" label="حساب جاری" required placeholder="انتخاب" value={bank}
          options={bankOptions} onChange={event => setBank(event.target.value)} error={fieldErrors.bank_account_id} />
      )}
      <TextField id="checkbook-reference" label="شناسه دسته‌چک" required maxLength={120} value={reference} onChange={(event) => setReference(event.target.value)} error={fieldErrors.reference} />
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField id="checkbook-first_leaf" label="شماره برگ اول" ltr inputMode="numeric" required value={first} onChange={(event) => setFirst(latinDigits(event.target.value))} error={fieldErrors.first_leaf} />
        <TextField id="checkbook-last_leaf" label="شماره برگ آخر" ltr inputMode="numeric" required value={last} onChange={(event) => setLast(latinDigits(event.target.value))} error={fieldErrors.last_leaf} />
      </div>
      {Boolean(branches.error || (!account && banks.error)) && <FormMessage>{errorMessage(branches.error || banks.error)}</FormMessage>}
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}

export function CheckEntry({ original, onClose, onCreated }: { original?: TreasuryCheck; onClose: () => void; onCreated: (record: TreasuryCheck) => void }) {
  const { company: { company_id: id }, can } = useCompany();
  const [direction, setDirection] = useState<Direction>(original?.direction ?? 'receipt');
  const [branch, setBranch] = useState(original?.branch_id ?? '');
  const [party, setParty] = useState(original?.counterparty_id ?? '');
  const [book, setBook] = useState('');
  const [leaf, setLeaf] = useState('');
  const [date, setDate] = useState(journalDateInput);
  const [due, setDue] = useState(journalDateInput);
  const [amount, setAmount] = useState(original?.amount_irr ?? '');
  const [reference, setReference] = useState('');
  const [evidence, setEvidence] = useState('');
  const [bookCreating, setBookCreating] = useState(false);
  const refs = useCreditReferences(branch);
  const books = useResource(direction === 'payment' && can('checkbooks', 'view') ? `checkbooks:${id}` : null, (signal) => creditInstrumentsApi.checkbooks(id, signal));
  const eligibleBooks = (books.data ?? []).filter(row => row.branch_id === (branch || null));
  const needsBook = direction === 'payment';
  const canViewBooks = can('checkbooks', 'view');
  const { busy, fieldErrors, formError, reject, submit, clearFieldErrors } = useFormSubmit('check-create');
  const key = useTradeDraftRequestKey();
  const toast = useToast();
  async function save() {
    const instrumentDate = journalDateToIso(date), dueDate = journalDateToIso(due);
    const errors: Record<string,string> = {};
    if (refs.branchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!party || (!original && !refs.partyOptions.some(option => option.value === party))) errors.counterparty_id = 'طرف حساب را انتخاب کنید.';
    if (!instrumentDate) errors.instrument_date = 'تاریخ معتبر وارد کنید.';
    if (!dueDate || (instrumentDate && dueDate < instrumentDate)) errors.due_date = 'سررسید باید در تاریخ چک یا پس از آن باشد.';
    if (!positiveRial(amount)) errors.amount_irr = 'مبلغ مثبت ریالی وارد کنید.';
    if (!reference.trim()) errors.reference = 'مرجع چک را وارد کنید.';
    if (!evidence.trim()) errors.evidence = 'مدرک چک را وارد کنید.';
    const currentBook = eligibleBooks.find((row) => row.id === book);
    if (direction === 'payment' && !currentBook) errors.checkbook_id = 'دسته‌چک را انتخاب کنید.';
    if (direction === 'payment' && (!validLeaf(leaf) || (currentBook && (Number(leaf) < currentBook.first_leaf || Number(leaf) > currentBook.last_leaf)))) errors.leaf_number = 'شماره برگ معتبر از این دسته‌چک را وارد کنید.';
    if (Object.keys(errors).length || !instrumentDate || !dueDate) { reject(errors); return; }
    const body = { direction, branch_id: branch || null, counterparty_id: party, reference: reference.trim(), evidence: evidence.trim(),
      instrument_date: instrumentDate, due_date: dueDate, amount_irr: amount,
      ...(direction === 'payment' ? { checkbook_id: book, leaf_number: Number(leaf) } : {}), replaces_check_id: original?.id ?? null };
    const result = await submit(() => creditInstrumentsApi.registerCheck(id, body, key(body)));
    if (result) { toast.success('چک ثبت شد.'); onCreated(result); }
  }
  return <>
    <TreasuryEntry id="check-form" title={original ? 'ثبت چک جایگزین' : 'ثبت چک'} icon={<BanknoteIcon size={24} />}
      busy={busy} disabled={refs.parties.loading || refs.branches.loading || books.loading || (needsBook && !canViewBooks)}
      onClose={onClose} save={save} submitLabel="ثبت چک" summaryLabel="خلاصهٔ چک"
      summary={<TreasurySummary label="مبلغ چک" amount={positiveRial(amount) ? amount : null} />}>
    <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
      {!original && <SelectField id="check-create-direction" label="نوع چک" required disabled={busy} value={direction}
        options={[{ value: 'receipt', label: 'دریافتی' }, { value: 'payment', label: 'پرداختی' }]}
        onChange={event => {
          setDirection(event.target.value as Direction);
          setBook('');
          setLeaf('');
          clearFieldErrors(['checkbook_id', 'leaf_number']);
        }} />}
      <SelectField id="check-create-branch_id" label="شعبه" required={refs.branchRequired} placeholder="انتخاب شعبه" disabled={Boolean(original)} value={branch} options={refs.branchOptions}
        onChange={(event) => { setBranch(event.target.value); setParty(''); setBook(''); setLeaf(''); }} error={fieldErrors.branch_id} />
      <SelectField id="check-create-counterparty_id" label="طرف حساب" required disabled={Boolean(original)} value={party} placeholder="انتخاب" options={refs.partyOptions} onChange={(event) => setParty(event.target.value)} error={fieldErrors.counterparty_id} />
      {direction === 'payment' && <>
        <div className="min-w-0 space-y-2">
          <SelectField id="check-create-checkbook_id" label="دسته‌چک" required placeholder="انتخاب" value={book} options={eligibleBooks.map((row) => ({ value: row.id, label: `${row.reference} · ${row.first_leaf} تا ${row.last_leaf}` }))} onChange={(event) => { setBook(event.target.value); setLeaf(''); clearFieldErrors(['checkbook_id', 'leaf_number']); }} error={fieldErrors.checkbook_id} />
        {!canViewBooks && <FormMessage>برای ثبت چک پرداختی، دسترسی مشاهدهٔ دسته‌چک لازم است.</FormMessage>}
        {canViewBooks && !books.loading && !books.error && !eligibleBooks.length &&
          <p className="text-sm text-muted">برای این شعبه دسته‌چکی ثبت نشده است.</p>}
        {canViewBooks && can('checkbooks', 'create') && can('bank_accounts', 'view') && (
          <Button className="justify-self-start" variant="secondary" onClick={() => setBookCreating(true)}>ثبت دسته‌چک</Button>
        )}
        </div>
        <TextField id="check-create-leaf_number" label="شماره برگ" required ltr inputMode="numeric" value={leaf} onChange={(event) => setLeaf(latinDigits(event.target.value))} error={fieldErrors.leaf_number} />
      </>}
      <TextField id="check-create-instrument_date" label="تاریخ چک (شمسی)" calendar required ltr value={date} onChange={(event) => setDate(event.target.value)} error={fieldErrors.instrument_date} />
      <TextField id="check-create-due_date" label="سررسید (شمسی)" calendar required ltr value={due} onChange={(event) => setDue(event.target.value)} error={fieldErrors.due_date} />
      <AmountField id="check-create-amount_irr" label="مبلغ چک (ریال)" required disabled={Boolean(original)} value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr} />
      <TextField id="check-create-reference" label="شناسه چک" required maxLength={120} value={reference} onChange={(event) => setReference(event.target.value)} error={fieldErrors.reference} />
      <div className="col-span-full"><TextAreaField id="check-create-evidence" label="مدرک چک" required maxLength={240} value={evidence} onChange={(event) => setEvidence(event.target.value)} error={fieldErrors.evidence} /></div>
      {Boolean(refs.branches.error || refs.parties.error || books.error) && <FormMessage>{errorMessage(refs.branches.error || refs.parties.error || books.error)}</FormMessage>}
      <FormMessage>{formError}</FormMessage>
    </div>
    </TreasuryEntry>
    <DialogPresence>{bookCreating && <CheckbookCreateDialog initialBranch={branch} onClose={() => setBookCreating(false)} onCreated={(row) => { setBookCreating(false); books.reload(); if (row.branch_id === (branch || null)) { setBook(row.id); setLeaf(''); } }} />}</DialogPresence>
  </>;
}
