'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import { masterApi, masterDataKind } from '@/lib/api/master-data';
import { operationScope } from '@/lib/treasury-navigation';
import { errorMessage } from '@/lib/api/messages';
import { treasuryDocumentsApi, type CashOperationKind, type DocumentInput, type TreasuryDocument } from '@/lib/api/treasury-documents';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { adjustmentAccounts, operationLabels } from './cash-operation-types';

export function CashOperationCreateDialog({ kinds, onClose, onCreated }: {
  kinds: CashOperationKind[]; onClose: () => void; onCreated: (record: TreasuryDocument) => void;
}) {
  const { company: { company_id: id }, can, access } = useCompany();
  const [kind, setKind] = useState(kinds[0]);
  const [date, setDate] = useState(journalDateInput);
  const [branch, setBranch] = useState('');
  const [scope, setScope] = useState('');
  const [instrument, setInstrument] = useState('');
  const [account, setAccount] = useState('');
  const [amount, setAmount] = useState('');
  const [reference, setReference] = useState('');
  const [evidence, setEvidence] = useState('');
  const { busy, reject, fieldErrors, formError, submit, clearErrors } = useFormSubmit('cash-op', kind === 'petty_funding' || kind === 'petty_return' ? {} : { instrument_id: 'scope_id' });
  const key = useTradeDraftRequestKey();
  const toast = useToast();
  const count = kind === 'cash_count';
  const petty = kind.startsWith('petty_');
  const expense = kind === 'petty_expense';
  const movement = kind === 'petty_funding' || kind === 'petty_return';
  const scopeKind = operationScope(kind);
  const scopeModule = masterDataKind[scopeKind].module;
  const branchRequired = access?.branch_scope === 'selected';
  const branches = useResource(can('branches', 'view') ? `treasury-branches:${id}` : null, (signal) => accessApi.listBranches(id, { signal }));
  const scopes = useResource(can(scopeModule, 'view') ? `treasury-scope:${id}:${scopeKind}` : null, (signal) => masterApi.list(id, scopeKind, signal));
  const cash = useResource(movement && can('cashboxes','view') ? `treasury-cash:${id}` : null, (signal) => masterApi.list(id, 'cash_box', signal));
  const bank = useResource(movement && can('bank_accounts','view') ? `treasury-banks:${id}` : null, (signal) => masterApi.list(id, 'bank_account', signal));
  const chart = useResource(expense && can('chart_of_accounts','view') ? `treasury-chart:${id}` : null, (signal) => chartApi.accounts(id, { signal }));
  const scopeOptions = (scopes.data ?? []).filter((row) => row.is_active &&
    (scopeKind === 'employee' || row.currency_code === 'IRR') &&
    (count ? (row.branch_id ?? '') === branch : !row.branch_id || row.branch_id === branch));
  const instruments = [...(cash.data ?? []), ...(bank.data ?? [])].filter((row) => row.is_active && row.currency_code === 'IRR' && (!row.branch_id || row.branch_id === branch));
  const expenseAccounts = adjustmentAccounts(chart.data ?? [], 'debit', true);
  const loadError = branches.error || scopes.error || cash.error || bank.error || chart.error;
  const loading = branches.loading || scopes.loading || cash.loading || bank.loading || chart.loading;

  async function save() {
    const iso = journalDateToIso(date);
    const chosen = instruments.find((row) => row.id === instrument);
    const errors: Record<string, string> = {};
    if (!iso) errors.document_date = 'تاریخ معتبر وارد کنید.';
    if (branchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!scopeOptions.some((row) => row.id === scope)) errors.scope_id = 'حساب یا شخص را انتخاب کنید.';
    if (movement && !chosen) errors.instrument_id = 'بانک یا صندوق را انتخاب کنید.';
    if (expense && !expenseAccounts.some((row) => row.id === account)) errors.counter_account_id = 'حساب هزینه را انتخاب کنید.';
    if (!/^\d{1,24}$/.test(amount) || (!count && !/[1-9]/.test(amount))) errors.amount_irr = 'مبلغ صحیح به ریال وارد کنید.';
    if (!reference.trim()) errors.reference = 'مرجع عملیات را وارد کنید.';
    if (!evidence.trim()) errors.evidence = 'مدرک عملیات را وارد کنید.';
    if (!iso || Object.keys(errors).length) { reject(errors); return; }
    const body: DocumentInput = {
      kind, scope_id: scope, branch_id: branch || null, document_date: iso,
      reference: reference.trim(), evidence: evidence.trim(), amount_irr: amount,
      ...(movement && chosen ? { instrument_id: chosen.id, instrument_kind: chosen.kind as 'cash_box' | 'bank_account' } : {}),
      ...(expense ? { counter_account_id: account } : {}),
    };
    const result = await submit(() => treasuryDocumentsApi.create(id, body, key(body)));
    if (result) { toast.success('عملیات ثبت شد.'); onCreated(result); }
  }

  function changeKind(value: string) {
    const next = kinds.find(option => option === value);
    if (!next || next === kind) return;
    if (operationScope(next) !== scopeKind) setScope('');
    setKind(next);
    setInstrument('');
    setAccount('');
    clearErrors();
  }

  return <Dialog open placement="end" title={`ثبت ${operationLabels[kind]}`} onClose={() => { if (!busy) onClose(); }}
    footer={<><Button variant="secondary" disabled={busy} onClick={onClose}>انصراف</Button><Button busy={busy} disabled={loading || Boolean(loadError)} busyLabel="در حال ثبت" onClick={save}>ثبت اولیه</Button></>}>
    <div className="grid gap-4">
      {kinds.length > 1 && <SelectField id="cash-op-kind" label="نوع عملیات" required disabled={busy}
        value={kind} options={kinds.map(value => ({ value, label: operationLabels[value] }))}
        onChange={event => changeKind(event.target.value)} />}
      <TextField id="cash-op-document_date" label="تاریخ (شمسی)" calendar ltr required value={date} onChange={(event) => setDate(event.target.value)} error={fieldErrors.document_date} />
      {can('branches','view') && <SelectField id="cash-op-branch_id" label="شعبه" required={branchRequired} value={branch}
        options={[{ value: '', label: branchRequired ? 'انتخاب شعبه' : 'شعبه مرکزی' }, ...(branches.data ?? []).filter((row) => row.is_active && (!branchRequired || access.branch_ids.includes(row.id))).map((row) => ({ value: row.id, label: row.name }))]}
        onChange={(event) => { setBranch(event.target.value); setScope(''); setInstrument(''); }} error={fieldErrors.branch_id} />}
      <SelectField id="cash-op-scope_id" label={count ? 'صندوق' : petty ? 'مسئول تنخواه' : 'حساب بانکی'} required placeholder="انتخاب" value={scope}
        options={scopeOptions.map((row) => ({ value: row.id, label: row.name }))} onChange={(event) => setScope(event.target.value)} error={fieldErrors.scope_id ?? (!movement ? fieldErrors.instrument_id : undefined)} />
      {movement && <SelectField id="cash-op-instrument_id" label={kind === 'petty_funding' ? 'مبدأ وجه' : 'مقصد برگشت'} required placeholder="انتخاب بانک یا صندوق" value={instrument}
        options={instruments.map((row) => ({ value: row.id, label: `${row.kind === 'cash_box' ? 'صندوق' : 'بانک'} · ${row.name}` }))} onChange={(event) => setInstrument(event.target.value)} error={fieldErrors.instrument_id} />}
      {expense && <SelectField id="cash-op-counter_account_id" label="حساب هزینه" required placeholder="انتخاب حساب معین" value={account}
        options={expenseAccounts.map((row) => ({ value: row.id, label: `${row.code} · ${row.title}` }))} onChange={(event) => setAccount(event.target.value)} error={fieldErrors.counter_account_id} />}
      <AmountField id="cash-op-amount_irr" label={count ? 'مبلغ شمارش‌شده (ریال)' : 'مبلغ (ریال)'} required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr} />
      <TextField id="cash-op-reference" label="مرجع" required maxLength={120} value={reference} onChange={(event) => setReference(event.target.value)} error={fieldErrors.reference} />
      <TextAreaField id="cash-op-evidence" label="مدرک عملیات" required maxLength={240} value={evidence} onChange={(event) => setEvidence(event.target.value)} error={fieldErrors.evidence} />
      {Boolean(loadError) && <FormMessage>{errorMessage(loadError)}</FormMessage>}
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
