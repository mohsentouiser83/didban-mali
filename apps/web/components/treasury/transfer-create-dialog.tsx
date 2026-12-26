'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { DocumentEntryFields } from '@/components/ui/document-entry';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { accessApi } from '@/lib/api/access';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { treasuryApi, type TreasuryTransfer } from '@/lib/api/treasury';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { positiveRials } from '@/lib/settlement-amounts';

import { BankFeeField, bankFeeError } from './bank-fee-field';
import { bankDetails, TreasurySummary } from './treasury-summary';
import { Panel } from '@/components/ui/panel';
import { DocumentEntryLayout } from '@/components/ui/document-entry';

type TransferProps = {
  original?: TreasuryTransfer;
  onClose: () => void;
  onCreated: (record: TreasuryTransfer) => void;
};

export function TransferCreateDialog({ original, onClose, onCreated }: TransferProps) {
  const draft = useTransferDraft({ original, onCreated });
  return <Dialog open title={original ? 'ثبت انتقال جایگزین' : 'ثبت انتقال وجه'} placement="end"
    onClose={() => { if (!draft.busy) onClose(); }}
    footer={<><Button variant="cancel" disabled={draft.busy} onClick={onClose}>انصراف</Button>{draft.submitButton}</>}>
    <DocumentEntryLayout embedded summaryLabel="خلاصهٔ انتقال" summary={draft.summary}>
      <Panel className="grid min-w-0 gap-3 @container">
        {draft.headerFields}
        {draft.fields}
      </Panel>
    </DocumentEntryLayout>
  </Dialog>;
}

export function useTransferDraft({ original, onCreated, enabled = true }: {
  enabled?: boolean;
  original?: TreasuryTransfer;
  onCreated?: (record: TreasuryTransfer) => void;
}) {
  const { company: { company_id: id }, can, access } = useCompany();
  const [date, setDate] = useState(journalDateInput);
  const [branch, setBranch] = useState(original?.branch_id ?? '');
  const [sourceId, setSourceId] = useState(original?.source_id ?? '');
  const [destinationId, setDestinationId] = useState(original?.destination_id ?? '');
  const [amount, setAmount] = useState(original?.amount_irr ?? '');
  const [fee, setFee] = useState('');
  const [reference, setReference] = useState(original?.reference ?? '');
  const { fieldErrors, formError, busy, reject, submit } = useFormSubmit('transfer-create');
  const request = useTradeDraftRequestKey();
  const toast = useToast();

  const branches = useResource(enabled && can('branches', 'view') ? `treasury-branches:${id}` : null,
    (signal) => accessApi.listBranches(id, { signal }));
  const cash = useResource(enabled && can('cashboxes', 'view') ? `treasury-cash:${id}` : null,
    (signal) => masterApi.list(id, 'cash_box', signal));
  const banks = useResource(enabled && can('bank_accounts', 'view') ? `treasury-banks:${id}` : null,
    (signal) => masterApi.list(id, 'bank_account', signal));

  const instruments = [...(cash.data ?? []), ...(banks.data ?? [])]
    .filter((row) => row.is_active && row.currency_code === 'IRR' && (!row.branch_id || row.branch_id === branch));
  const branchRequired = access?.branch_scope === 'selected';
  const showFee = instruments.some(row => row.id === sourceId && row.kind === 'bank_account');
  const options = instruments.map((row) => ({ value: row.id, label: `${row.kind === 'cash_box' ? 'صندوق' : 'بانک'} · ${row.name}` }));
  const branchOptions = [
    ...(!branchRequired ? [{ value: '', label: 'شعبه مرکزی' }] : []),
    ...(branches.data ?? []).filter((row) => row.is_active && (access?.branch_scope !== 'selected' || access.branch_ids.includes(row.id)))
      .map((row) => ({ value: row.id, label: row.name })),
  ];
  const loading = branches.loading || cash.loading || banks.loading;
  const loadError = branches.error || cash.error || banks.error;

  async function save() {
    const iso = journalDateToIso(date);
    const source = instruments.find((row) => row.id === sourceId);
    const destination = instruments.find((row) => row.id === destinationId);
    const errors: Record<string, string> = {};
    if (!iso) errors.transfer_date = 'تاریخ معتبر وارد کنید.';
    if (branchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!source) errors.source_id = 'مبدأ را انتخاب کنید.';
    if (!destination || sourceId === destinationId) errors.destination_id = 'مقصد متفاوتی انتخاب کنید.';
    if (!positiveRials(amount)) errors.amount_irr = 'مبلغ مثبت و صحیح به ریال وارد کنید.';
    const feeError = showFee && bankFeeError(amount, fee, 'transfer');
    if (feeError) errors.bank_fee_irr = feeError;
    if (!reference.trim()) errors.reference = 'مرجع انتقال را وارد کنید.';
    if (Object.keys(errors).length || !iso || !source || !destination) { reject(errors); return; }
    const body = {
      transfer_date: iso, branch_id: branch || null,
      source_kind: source.kind as 'cash_box' | 'bank_account', source_id: sourceId,
      destination_kind: destination.kind as 'cash_box' | 'bank_account', destination_id: destinationId,
      amount_irr: amount, ...(showFee && fee ? { bank_fee_irr: fee } : {}),
      reference: reference.trim(), replaces_transfer_id: original?.id ?? null,
    };
    const result = await submit(() => treasuryApi.create(id, body, request(body)));
    if (result) {
      toast.success('انتقال وجه ثبت اولیه شد.');
      onCreated?.(result);
    }
  }

  return {
    busy, save, unavailable: loading || Boolean(loadError),
    summary: <TreasurySummary label="مبلغ انتقال" amount={positiveRials(amount) ? amount : null}
      details={showFee ? bankDetails(amount, fee, 'transfer') : []} />,
    submitButton: <Button busy={busy} disabled={loading || Boolean(loadError)} busyLabel="در حال ثبت" onClick={save}>ثبت اولیه</Button>,
    headerFields: <DocumentEntryFields>
      <TextField id="transfer-create-transfer_date" label="تاریخ انتقال" calendar required ltr value={date} onChange={(event) => setDate(event.target.value)} error={fieldErrors.transfer_date} />
      {can('branches', 'view') && <SelectField id="transfer-create-branch_id" label="شعبه" required={branchRequired} placeholder="انتخاب شعبه" value={branch} disabled={Boolean(original)}
        options={branchOptions} onChange={(event) => { setBranch(event.target.value); setSourceId(''); setDestinationId(''); }} error={fieldErrors.branch_id} />}
      <TextField id="transfer-create-reference" label="مرجع انتقال" required maxLength={120} value={reference} onChange={(event) => setReference(event.target.value)} error={fieldErrors.reference} />
    </DocumentEntryFields>,
    fields: <div className="grid gap-3">
      <div className="grid min-w-0 gap-2 sm:grid-cols-2">
        <SelectField id="transfer-create-source_id" label="مبدأ وجه" required placeholder="انتخاب بانک یا صندوق" value={sourceId}
          options={options.filter(row => row.value !== destinationId)} onChange={event => {
            setSourceId(event.target.value);
            setFee('');
          }} error={fieldErrors.source_id} />
        <SelectField id="transfer-create-destination_id" label="مقصد وجه" required placeholder="انتخاب بانک یا صندوق" value={destinationId}
          options={options.filter(row => row.value !== sourceId)} onChange={(event) => setDestinationId(event.target.value)} error={fieldErrors.destination_id} />
      </div>
      {!loading && !loadError && instruments.length < 2 && <div className="flex flex-col items-start gap-2 rounded-control border border-border bg-surface p-3 text-sm">
        برای ثبت انتقال، دو حساب یا صندوق ریالی فعال لازم است.
        <div className="flex flex-wrap gap-2">{can('bank_accounts', 'create') && <ButtonLink href={`/companies/${id}/settings/master-data/bank_account`}>حساب‌های بانکی</ButtonLink>}
          {can('cashboxes', 'create') && <ButtonLink href={`/companies/${id}/settings/master-data/cash_box`}>صندوق‌ها</ButtonLink>}</div>
      </div>}
      <div className="grid min-w-0 gap-2 sm:grid-cols-2">
        <AmountField id="transfer-create-amount_irr" label="مبلغ انتقال (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr} />
        {showFee && <BankFeeField id="transfer-create-bank_fee_irr" amount={amount} fee={fee}
          direction="transfer" onChange={setFee} error={fieldErrors.bank_fee_irr} />}
      </div>
      {Boolean(loadError) && <FormMessage>{errorMessage(loadError)}</FormMessage>}
      <FormMessage>{formError}</FormMessage>
    </div>,
  };
}
