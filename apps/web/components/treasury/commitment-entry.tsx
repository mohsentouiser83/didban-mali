'use client';

import { useState } from 'react';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { DocumentEntryLines } from '@/components/ui/document-entry';
import { TreasuryEntry } from './treasury-entry';
import { TreasurySummary } from './treasury-summary';
import { Button } from '@/components/ui/button';
import { AmountField } from '@/components/ui/amount-field';
import { FormMessage, TextField, TextAreaField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { creditInstrumentsApi, type Commitment, type CommitmentKind, type LoanClass, type InstallmentInput } from '@/lib/api/credit-instruments';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { toPersianDigits } from '@/lib/format';
import { positiveRial, wholeRial, useCreditReferences } from './credit-controls';

export const commitmentLabels: Record<CommitmentKind,string>={loan:'تسهیلات',guarantee_given:'ضمانت‌نامه صادر‌شده',guarantee_received:'ضمانت‌نامه دریافتی'};
type Row = InstallmentInput & {key:number};
export function CommitmentEntry({kind,onClose,onCreated}:{kind:CommitmentKind;onClose:()=>void;onCreated:(record:Commitment)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [branch,setBranch]=useState(''),[party,setParty]=useState(''),[bank,setBank]=useState('');
  const [loanClass,setLoanClass]=useState<LoanClass>('short_term'),[date,setDate]=useState(journalDateInput),[maturity,setMaturity]=useState(journalDateInput);
  const [amount,setAmount]=useState(''),[reference,setReference]=useState(''),[evidence,setEvidence]=useState('');
  const [rows,setRows]=useState<Row[]>([{key:0,due_date:journalDateInput(),principal_irr:'0',interest_irr:'0',penalty_irr:'0'}]),[nextKey,setNextKey]=useState(1);
  const refs=useCreditReferences(branch);
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('commitment'),key=useTradeDraftRequestKey(),toast=useToast();
  const loan=kind==='loan';
  const principalTotal=rows.every(row=>wholeRial(row.principal_irr))?rows.reduce((sum,row)=>sum+BigInt(row.principal_irr),0n).toString():null;

  function updateRow(rowKey:number, field:keyof InstallmentInput,value:string){setRows(current=>current.map(row=>row.key===rowKey?{...row,[field]:value}:row));}
  function add(){setRows(current=>[...current,{key:nextKey,due_date:maturity,principal_irr:'0',interest_irr:'0',penalty_irr:'0'}]);setNextKey(nextKey+1);}
  async function save(){
    const iso=journalDateToIso(date),end=journalDateToIso(maturity),errors:Record<string,string>={};
    if(refs.branchRequired&&!branch)errors.branch_id='شعبه را انتخاب کنید.';
    if(!refs.partyOptions.some(option => option.value === party))errors.counterparty_id='طرف حساب را انتخاب کنید.';
    if(!iso)errors.document_date='تاریخ معتبر وارد کنید.';
    if(!end||(iso&&end<iso))errors.maturity_date='تاریخ سررسید معتبر وارد کنید.';
    if(!positiveRial(amount))errors.amount_irr='مبلغ مثبت ریالی وارد کنید.';
    if(!reference.trim())errors.reference='مرجع قرارداد را وارد کنید.';
    if(!evidence.trim())errors.evidence='مدرک قرارداد را وارد کنید.';
    const installments=rows.map(({due_date,principal_irr,interest_irr,penalty_irr})=>({
      due_date: journalDateToIso(due_date) ?? '', principal_irr, interest_irr, penalty_irr: penalty_irr || '0',
    }));
    if(loan){
      if(!refs.bankOptions.some(option => option.value === bank))errors.bank_account_id='حساب بانکی را انتخاب کنید.';
      if(!rows.length||!principalTotal||!positiveRial(amount)||BigInt(principalTotal)!==BigInt(amount))errors.installments='جمع اصل اقساط باید برابر مبلغ تسهیلات باشد.';
      installments.forEach((row, index) => {
        const field = `installments.${index}`;
        if (!row.due_date || !iso || !end || row.due_date < iso || row.due_date > end) {
          errors[field + '.due_date'] = 'سررسید قسط باید در بازهٔ قرارداد باشد.';
        }
        const parts = ['principal_irr','interest_irr','penalty_irr'] as const;
        for (const part of parts) {
          if (!wholeRial(row[part])) errors[field + '.' + part] = 'مبلغ صحیح ریالی وارد کنید.';
        }
        if (parts.every(part => wholeRial(row[part])) && !parts.some(part => positiveRial(row[part]))) {
          errors[field + '.principal_irr'] = 'حداقل یک مبلغ قسط باید مثبت باشد.';
        }
      });
    }
    if(Object.keys(errors).length||!iso||!end){reject(errors);return;}
    const body={kind,branch_id:branch||null,counterparty_id:party,document_date:iso,maturity_date:end,amount_irr:amount,reference:reference.trim(),evidence:evidence.trim(),...(loan?{bank_account_id:bank,loan_class:loanClass,installments}:{})};
    const row=await submit(()=>creditInstrumentsApi.registerCommitment(id,body,key(body)));
    if(row){toast.success('تعهد ثبت شد.');onCreated(row);}
  }
  return <TreasuryEntry id="commitment-form" title={`ثبت ${commitmentLabels[kind]}`} icon={<BankIcon size={24} />}
    busy={busy} disabled={refs.parties.loading || refs.branches.loading || (loan && refs.banks.loading)}
    lines={loan && <DocumentEntryLines id="commitment-installments" title={`برنامه اقساط (${toPersianDigits(String(rows.length))})`}
        error={fieldErrors.installments} add={{ label: 'افزودن قسط', disabled: busy || rows.length >= 240, onClick: add }}>
        {rows.map((row,index) => <li key={row.key} className="grid min-w-0 gap-3 py-3">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">قسط {toPersianDigits(String(index+1))}</span>
            {rows.length > 1 && <Button variant="ghost" disabled={busy} onClick={() => setRows(current => current.filter(item => item.key !== row.key))}>حذف قسط</Button>}
          </div>
          <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
            <TextField id={`commitment-installments.${index}.due_date`} label="سررسید قسط" calendar ltr required
              value={row.due_date} onChange={event => updateRow(row.key, 'due_date', event.target.value)}
              error={fieldErrors[`installments.${index}.due_date`]} />
            {([['principal_irr','اصل'],['interest_irr','سود'],['penalty_irr','جریمه']] as const).map(([field,label]) =>
              <AmountField key={field} id={`commitment-installments.${index}.${field}`} label={`${label} (ریال)`}
                required={field !== 'penalty_irr'} value={row[field]} onValueChange={value => updateRow(row.key,field,value)}
                error={fieldErrors[`installments.${index}.${field}`]} />)}
          </div>
        </li>)}
      </DocumentEntryLines>}
    onClose={onClose} save={save} summaryLabel="خلاصهٔ تعهد" summary={<TreasurySummary
      label={loan ? 'اصل تسهیلات' : 'مبلغ ضمانت‌نامه'} amount={positiveRial(amount) ? amount : null}
      details={loan ? [['جمع اصل اقساط', principalTotal === null ? 'نامشخص' : formatOrderAmount(principalTotal)]] : []} />}>
      <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
        <SelectField id="commitment-branch_id" label="شعبه" placeholder="انتخاب شعبه" required={refs.branchRequired} value={branch} options={refs.branchOptions} onChange={(event)=>{setBranch(event.target.value);setParty('');setBank('');}} error={fieldErrors.branch_id}/>
        <SelectField id="commitment-counterparty_id" label="طرف حساب" required placeholder="انتخاب" value={party} options={refs.partyOptions} onChange={(event)=>setParty(event.target.value)} error={fieldErrors.counterparty_id}/>
        <TextField id="commitment-document_date" label="تاریخ قرارداد (شمسی)" calendar ltr required value={date} onChange={(event)=>setDate(event.target.value)} error={fieldErrors.document_date}/>
        <TextField id="commitment-maturity_date" label="سررسید (شمسی)" calendar ltr required value={maturity} onChange={(event)=>setMaturity(event.target.value)} error={fieldErrors.maturity_date}/>
        <AmountField id="commitment-amount_irr" label={loan?'اصل تسهیلات (ریال)':'مبلغ ضمانت‌نامه (ریال)'} required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr}/>
        <TextField id="commitment-reference" label="مرجع قرارداد" required maxLength={120} value={reference} onChange={(event)=>setReference(event.target.value)} error={fieldErrors.reference}/>
        {loan&&<>
          <SelectField id="commitment-bank_account_id" label="حساب بانکی" required placeholder="انتخاب" value={bank} options={refs.bankOptions} onChange={(event)=>setBank(event.target.value)} error={fieldErrors.bank_account_id}/>
          <SelectField id="commitment-loan_class" label="طبقه‌بندی تسهیلات" required value={loanClass} options={[{value:'short_term',label:'کوتاه‌مدت'},{value:'long_term',label:'بلند‌مدت'}]} onChange={(event)=>setLoanClass(event.target.value as LoanClass)}/>
        </>}
      </div>
      <TextAreaField id="commitment-evidence" label="مدرک قرارداد" required maxLength={240} value={evidence} onChange={(event)=>setEvidence(event.target.value)} error={fieldErrors.evidence}/>
      <FormMessage>{formError}</FormMessage>
  </TreasuryEntry>;
}
