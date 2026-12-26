'use client';

import { useState } from 'react';
import { detailIcon } from '@/components/ui/detail';
import { FormMessage, TextField, TextAreaField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { AmountField } from '@/components/ui/amount-field';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { chartApi } from '@/lib/api/chart';
import type { InstallmentRecord, InstallmentAmounts } from '@/lib/api/credit-instruments';
import { treasuryDocumentsApi, type CheckEventKind, type CommitmentEventKind, type DocumentInput, type TreasuryDocument } from '@/lib/api/treasury-documents';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { errorMessage } from '@/lib/api/messages';
import { formatOrderAmount } from '@/lib/trade-orders';
import { treasuryDocumentLabels } from './cash-operation-types';
import { wholeRial, useCreditReferences } from './credit-controls';
import { TreasuryEntry } from './treasury-entry';
import { TreasurySummary } from './treasury-summary';

const componentLabels = { principal_irr:'اصل', interest_irr:'سود', penalty_irr:'جریمه' };
type Component = keyof InstallmentAmounts;

export function CreditEventEntry({ kind, scope, branch, amount, bankId, installment, onClose, onCreated, earliestDate, principalCode }: {
  kind: CheckEventKind | CommitmentEventKind; scope: string; branch: string | null; amount: string;
  bankId?: string; installment?: InstallmentRecord; onClose: () => void; onCreated: (record: TreasuryDocument) => void;
  earliestDate: string;
  principalCode?: string;
}) {
  const { company: { company_id: id }, can } = useCompany();
  const [date, setDate] = useState(() => {
    const today = journalDateInput();
    return earliestDate > (journalDateToIso(today) ?? '') ? journalDateInput(earliestDate) : today;
  });
  const [reference, setReference] = useState('');
  const [evidence, setEvidence] = useState('');
  const [bank, setBank] = useState(bankId??'');
  const [parts, setParts] = useState<InstallmentAmounts>(installment?.remaining??{principal_irr:'0',interest_irr:'0',penalty_irr:'0'});
  const [interestAccount, setInterestAccount] = useState('');
  const [penaltyAccount, setPenaltyAccount] = useState('');
  const refs = useCreditReferences(branch??'');
  const chart = useResource(installment && can('chart_of_accounts','view') ? `treasury-chart:${id}` : null,(signal)=>chartApi.accounts(id,{signal}));
  const accounts = (chart.data ?? [])
    .filter(row => row.is_active && row.level === 'subsidiary' && /^[348]/.test(row.code) && row.code !== principalCode)
    .map(row => ({ value: row.id, label: `${row.code} · ${row.title}` }));
  const { busy, reject, fieldErrors, formError, submit } = useFormSubmit('credit-event');
  const key = useTradeDraftRequestKey(), toast = useToast();
  const checkEvent = kind.startsWith('check_');
  const validParts = Object.values(parts).every(wholeRial);
  const total = installment ? validParts ? Object.values(parts).reduce((sum,value)=>sum+BigInt(value),0n).toString() : '' : amount;

  async function save() {
    const iso=journalDateToIso(date), errors:Record<string,string>={};
    if(!iso || iso < earliestDate)errors.document_date='تاریخ عملیات باید در تاریخ سند مبنا یا پس از آن باشد.';
    if(checkEvent&&(!bank||!refs.bankOptions.some(row => row.value === bank)))errors.instrument_id='حساب بانکی را انتخاب کنید.';
    if(installment){
      for(const field of Object.keys(componentLabels) as Component[]){
        if(!wholeRial(parts[field])||BigInt(parts[field])>BigInt(installment.remaining[field]))errors[field]='مبلغ را در محدوده مانده قسط وارد کنید.';
      }
      if(validParts && (!wholeRial(total) || total==='0'))errors.principal_irr='جمع پرداخت باید مثبت و حداکثر ۲۴ رقم باشد.';
      if(wholeRial(parts.interest_irr)&&BigInt(parts.interest_irr)>0n&&!accounts.some(row => row.value === interestAccount))errors.interest_account_id='حساب سود را انتخاب کنید.';
      if(wholeRial(parts.penalty_irr)&&BigInt(parts.penalty_irr)>0n&&!accounts.some(row => row.value === penaltyAccount))errors.penalty_account_id='حساب جریمه را انتخاب کنید.';
    }
    if(!reference.trim())errors.reference='مرجع عملیات را وارد کنید.';
    if(!evidence.trim())errors.evidence='مدرک عملیات را وارد کنید.';
    if(!iso||Object.keys(errors).length){reject(errors);return;}
    const body:DocumentInput={kind,scope_id:scope,branch_id:branch,document_date:iso,reference:reference.trim(),evidence:evidence.trim(),amount_irr:total,
      ...(checkEvent?{instrument_id:bank}:{}),...(installment?{installment_position:installment.position,...parts,...(BigInt(parts.interest_irr)>0n?{interest_account_id:interestAccount}:{}),...(BigInt(parts.penalty_irr)>0n?{penalty_account_id:penaltyAccount}:{})}:{})};
    const row=await submit(()=>treasuryDocumentsApi.create(id,body,key(body)));
    if(row){toast.success('عملیات ثبت اولیه شد.');onCreated(row);}
  }
  return <TreasuryEntry id="credit-event" title={treasuryDocumentLabels[kind]} icon={detailIcon("receipt")}
    busy={busy} onClose={onClose} save={save} summaryLabel="خلاصهٔ عملیات"
      summary={<TreasurySummary label="مبلغ عملیات" amount={wholeRial(total) ? total : null} />}>
    <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
      <TextField id="credit-event-document_date" label="تاریخ عملیات (شمسی)" calendar required ltr value={date} onChange={(event)=>setDate(event.target.value)} error={fieldErrors.document_date}/>
      {checkEvent&&<SelectField id="credit-event-instrument_id" label="حساب بانکی" required placeholder="انتخاب" value={bank} options={refs.bankOptions} disabled={Boolean(bankId)} onChange={(event)=>setBank(event.target.value)} error={fieldErrors.instrument_id}/>}
      {installment&&<>
        {(Object.keys(componentLabels) as Component[]).map(field=><AmountField key={field} id={`credit-event-${field}`} label={`${componentLabels[field]} (ریال)`} required value={parts[field]} onValueChange={(value)=>setParts(current=>({...current,[field]:value}))} error={fieldErrors[field]} hint={`مانده ${formatOrderAmount(installment.remaining[field])}`}/>)}
        {wholeRial(parts.interest_irr)&&BigInt(parts.interest_irr)>0n&&<SelectField id="credit-event-interest_account_id" label="حساب سود" required placeholder="انتخاب" value={interestAccount} options={accounts} onChange={(event)=>setInterestAccount(event.target.value)} error={fieldErrors.interest_account_id}/>}
        {wholeRial(parts.penalty_irr)&&BigInt(parts.penalty_irr)>0n&&<SelectField id="credit-event-penalty_account_id" label="حساب جریمه" required placeholder="انتخاب" value={penaltyAccount} options={accounts} onChange={(event)=>setPenaltyAccount(event.target.value)} error={fieldErrors.penalty_account_id}/>}
      </>}
      <TextField id="credit-event-reference" label="مرجع عملیات" required maxLength={120} value={reference} onChange={(event)=>setReference(event.target.value)} error={fieldErrors.reference}/>
      <div className="col-span-full"><TextAreaField id="credit-event-evidence" label="مدرک عملیات" required maxLength={240} value={evidence} onChange={(event)=>setEvidence(event.target.value)} error={fieldErrors.evidence}/></div>
      {Boolean(chart.error || refs.banks.error) && <FormMessage>{errorMessage(chart.error || refs.banks.error)}</FormMessage>}
      <FormMessage>{fieldErrors.amount_irr || formError}</FormMessage>
    </div>
  </TreasuryEntry>;
}
