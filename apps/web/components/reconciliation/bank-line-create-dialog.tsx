'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import type { MasterRecord } from '@/lib/api/master-data';
import { reconciliationApi } from '@/lib/api/reconciliation';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

export function BankLineCreateDialog({ accounts, initialAccount, onClose, onSaved }: {
  accounts: MasterRecord[]; initialAccount: string; onClose: () => void; onSaved: () => void;
}) {
  const { company: { company_id: id } } = useCompany();
  const [account, setAccount] = useState(accounts.some((row) => row.id === initialAccount) ? initialAccount : '');
  const [date, setDate] = useState(journalDateInput());
  const [direction, setDirection] = useState('deposit');
  const [amount, setAmount] = useState('');
  const [reference, setReference] = useState('');
  const [description, setDescription] = useState('');
  const { busy, fieldErrors, formError, reject, submit } = useFormSubmit('bank-create');
  const key = useTradeDraftRequestKey();
  const toast = useToast();

  async function save() {
    const valueDate = journalDateToIso(date);
    const errors: Record<string, string> = {};
    if (!account) errors.bank_account_id = 'حساب بانکی را انتخاب کنید.';
    if (!valueDate) errors.value_date = 'تاریخ معتبر وارد کنید.';
    if (!/^\d{1,26}$/.test(amount) || !/[1-9]/.test(amount)) errors.amount_irr = 'مبلغ مثبت و صحیح به ریال وارد کنید.';
    if (!reference.trim()) errors.external_id = 'شناسه تراکنش را وارد کنید.';
    if (!description.trim()) errors.description = 'شرح تراکنش را وارد کنید.';
    if (Object.keys(errors).length || !valueDate) { reject(errors); return; }
    const body = { bank_account_id: account, value_date: valueDate, amount_irr: direction === 'withdrawal' ? '-' + amount : amount,
      external_id: reference.trim(), description: description.trim() };
    if (await submit(() => reconciliationApi.create(id, body, key(body)))) {
      toast.success('تراکنش بانکی ثبت شد.');
      onSaved();
    }
  }

  return <Dialog open title="ثبت تراکنش بانکی" onClose={() => { if (!busy) onClose(); }}
    footer={<Button busy={busy} busyLabel="در حال ثبت" onClick={save}>ثبت تراکنش</Button>}>
    <div className="grid gap-4">
      <SelectField id="bank-create-bank_account_id" label="حساب بانکی" required value={account} placeholder="انتخاب حساب"
        options={accounts.map((row) => ({ value: row.id, label: row.name }))} onChange={(event) => setAccount(event.target.value)} error={fieldErrors.bank_account_id} />
      <TextField id="bank-create-value_date" label="تاریخ گردش (شمسی)" calendar required ltr value={date} onChange={(event) => setDate(event.target.value)} error={fieldErrors.value_date} />
      <SelectField id="bank-create-direction" label="نوع گردش" value={direction} options={[{ value: 'deposit', label: 'واریز' }, { value: 'withdrawal', label: 'برداشت' }]} onChange={(event) => setDirection(event.target.value)} />
      <AmountField id="bank-create-amount_irr" label="مبلغ (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr} />
      <TextField id="bank-create-external_id" label="شناسه تراکنش" required ltr maxLength={200} value={reference} onChange={(event) => setReference(event.target.value)} error={fieldErrors.external_id} />
      <TextField id="bank-create-description" label="شرح تراکنش" required maxLength={500} value={description} onChange={(event) => setDescription(event.target.value)} error={fieldErrors.description} />
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
