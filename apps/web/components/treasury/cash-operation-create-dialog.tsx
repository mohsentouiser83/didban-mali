'use client';

import { useState } from 'react';
import { DocumentEntryLayout } from '@/components/ui/document-entry';
import { TreasurySummary } from './treasury-summary';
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
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { treasuryDocumentsApi, type DocumentInput, type TreasuryDocument } from '@/lib/api/treasury-documents';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { operationLabels } from './cash-operation-types';

export function CashOperationCreateDialog({ onClose, onCreated }: {
  onClose: () => void; onCreated: (record: TreasuryDocument) => void;
}) {
  const { company: { company_id: id }, can, access } = useCompany();
  const [date, setDate] = useState(journalDateInput);
  const [branch, setBranch] = useState('');
  const [scope, setScope] = useState('');
  const [amount, setAmount] = useState('');
  const [reference, setReference] = useState('');
  const [evidence, setEvidence] = useState('');
  const { busy, reject, fieldErrors, formError, submit } = useFormSubmit('cash-op', { instrument_id: 'scope_id' });
  const key = useTradeDraftRequestKey();
  const toast = useToast();
  const branchRequired = access?.branch_scope === 'selected';
  const branches = useResource(can('branches', 'view') ? `treasury-branches:${id}` : null, (signal) => accessApi.listBranches(id, { signal }));
  const scopes = useResource(`treasury-scope:${id}:cash_box`, signal => masterApi.list(id, 'cash_box', signal));
  const scopeOptions = (scopes.data ?? []).filter(row =>
    row.is_active && row.currency_code === 'IRR' && (row.branch_id ?? '') === branch);
  const loadError = branches.error || scopes.error;
  const loading = branches.loading || scopes.loading;

  async function save() {
    const iso = journalDateToIso(date);
    const errors: Record<string, string> = {};
    if (!iso) errors.document_date = 'تاریخ معتبر وارد کنید.';
    if (branchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!scopeOptions.some((row) => row.id === scope)) errors.scope_id = 'صندوق را انتخاب کنید.';
    if (!/^\d{1,24}$/.test(amount)) errors.amount_irr = 'مبلغ صحیح به ریال وارد کنید.';
    if (!reference.trim()) errors.reference = 'مرجع عملیات را وارد کنید.';
    if (!evidence.trim()) errors.evidence = 'مدرک عملیات را وارد کنید.';
    if (!iso || Object.keys(errors).length) { reject(errors); return; }
    const body: DocumentInput = {
      kind: 'cash_count', scope_id: scope, branch_id: branch || null, document_date: iso,
      reference: reference.trim(), evidence: evidence.trim(), amount_irr: amount,
    };
    const result = await submit(() => treasuryDocumentsApi.create(id, body, key(body)));
    if (result) { toast.success('عملیات ثبت شد.'); onCreated(result); }
  }

  return <Dialog open placement="end" title={`ثبت ${operationLabels.cash_count}`} onClose={() => { if (!busy) onClose(); }}
    footer={<><Button variant="cancel" disabled={busy} onClick={onClose}>انصراف</Button><Button busy={busy} disabled={loading || Boolean(loadError)} busyLabel="در حال ثبت" onClick={save}>ثبت اولیه</Button></>}>
    <DocumentEntryLayout embedded summaryLabel="خلاصهٔ شمارش"
      summary={<TreasurySummary label="مبلغ شمارش‌شده" amount={/^\d{1,24}$/.test(amount) ? amount : null} />}>
    <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
      <TextField id="cash-op-document_date" label="تاریخ (شمسی)" calendar ltr required value={date} onChange={(event) => setDate(event.target.value)} error={fieldErrors.document_date} />
      {can('branches','view') && <SelectField id="cash-op-branch_id" label="شعبه" required={branchRequired} value={branch}
        options={[{ value: '', label: branchRequired ? 'انتخاب شعبه' : 'شعبه مرکزی' }, ...(branches.data ?? []).filter((row) => row.is_active && (!branchRequired || access.branch_ids.includes(row.id))).map((row) => ({ value: row.id, label: row.name }))]}
        onChange={(event) => { setBranch(event.target.value); setScope(''); }} error={fieldErrors.branch_id} />}
      <SelectField id="cash-op-scope_id" label="صندوق" required placeholder="انتخاب" value={scope}
        options={scopeOptions.map(row => ({ value: row.id, label: row.name }))}
        onChange={event => setScope(event.target.value)} error={fieldErrors.scope_id} />
      <AmountField id="cash-op-amount_irr" label="مبلغ شمارش‌شده (ریال)" required value={amount}
        onValueChange={setAmount} error={fieldErrors.amount_irr} />
      <TextField id="cash-op-reference" label="مرجع" required maxLength={120} value={reference} onChange={(event) => setReference(event.target.value)} error={fieldErrors.reference} />
      <div className="col-span-full"><TextAreaField id="cash-op-evidence" label="مدرک عملیات" required maxLength={240} value={evidence} onChange={(event) => setEvidence(event.target.value)} error={fieldErrors.evidence} /></div>
      {Boolean(loadError) && <FormMessage>{errorMessage(loadError)}</FormMessage>}
      <FormMessage>{formError}</FormMessage>
    </div>
    </DocumentEntryLayout>
  </Dialog>;
}
