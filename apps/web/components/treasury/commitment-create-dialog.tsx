'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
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

export const commitmentLabels: Record<CommitmentKind,string>={loan:'تسهیلات',guarantee_given:'ضمانت‌نامه صادرشده',guarantee_received:'ضمانت‌نامه دریافتی'};
type Row = InstallmentInput & {key:number};
export function CommitmentCreateDialog({onClose,onCreated}:{onClose:()=>void;onCreated:(record:Commitment)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [kind,setKind]=useState<CommitmentKind>('loan'),[branch,setBranch]=useState(''),[party,setParty]=useState(''),[bank,setBank]=useState('');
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
    if(!party)errors.counterparty_id='طرف حساب را انتخاب کنید.';
    if(!iso)errors.document_date='تاریخ معتبر وارد کنید.';
    if(!end||(iso&&end<iso))errors.maturity_date='تاریخ سررسید معتبر وارد کنید.';
    if(!positiveRial(amount))errors.amount_irr='مبلغ مثبت ریالی وارد کنید.';
    if(!reference.trim())errors.reference='مرجع قرارداد را وارد کنید.';
    if(!evidence.trim())errors.evidence='مدرک قرارداد را وارد کنید.';
    const installments=rows.map(({due_date,principal_irr,interest_irr,penalty_irr})=>({due_date:journalDateToIso(due_date)??'',principal_irr,interest_irr,penalty_irr}));
    if(loan){
      if(!bank)errors.bank_account_id='حساب بانکی را انتخاب کنید.';
      if(!principalTotal||!positiveRial(amount)||BigInt(principalTotal)!==BigInt(amount))errors.installments='جمع اصل اقساط باید برابر مبلغ تسهیلات باشد.';
      for(const row of installments){
        if(!row.due_date||!iso||!end||row.due_date<iso||row.due_date>end||![row.principal_irr,row.interest_irr,row.penalty_irr].every(wholeRial)||![row.principal_irr,row.interest_irr,row.penalty_irr].some(positiveRial)){
          errors.installments='تاریخ و مبالغ همه اقساط را بررسی کنید.';break;
        }
      }
    }
    if(Object.keys(errors).length||!iso||!end){reject(errors);return;}
    const body={kind,branch_id:branch||null,counterparty_id:party,document_date:iso,maturity_date:end,amount_irr:amount,reference:reference.trim(),evidence:evidence.trim(),...(loan?{bank_account_id:bank,loan_class:loanClass,installments}:{})};
    const row=await submit(()=>creditInstrumentsApi.registerCommitment(id,body,key(body)));
    if(row){toast.success('تعهد ثبت شد.');onCreated(row);}
  }
  return <Dialog open size="lg" placement="end" title="ثبت تسهیلات یا ضمانت‌نامه" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={save}>ثبت اولیه</Button>}>
    <div className="grid gap-4">
      <SelectField id="commitment-kind" label="نوع تعهد" value={kind} options={Object.entries(commitmentLabels).map(([value,label])=>({value,label}))} onChange={(event)=>setKind(event.target.value as CommitmentKind)}/>
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField id="commitment-branch_id" label="شعبه" required={refs.branchRequired} value={branch} options={refs.branchOptions} onChange={(event)=>{setBranch(event.target.value);setParty('');setBank('');}} error={fieldErrors.branch_id}/>
        <SelectField id="commitment-counterparty_id" label="طرف حساب" required placeholder="انتخاب" value={party} options={refs.partyOptions} onChange={(event)=>setParty(event.target.value)} error={fieldErrors.counterparty_id}/>
        <TextField id="commitment-document_date" label="تاریخ قرارداد (شمسی)" calendar ltr required value={date} onChange={(event)=>setDate(event.target.value)} error={fieldErrors.document_date}/>
        <TextField id="commitment-maturity_date" label="سررسید (شمسی)" calendar ltr required value={maturity} onChange={(event)=>setMaturity(event.target.value)} error={fieldErrors.maturity_date}/>
        <AmountField id="commitment-amount_irr" label={loan?'اصل تسهیلات (ریال)':'مبلغ ضمانت‌نامه (ریال)'} required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr}/>
        <TextField id="commitment-reference" label="مرجع قرارداد" required maxLength={120} value={reference} onChange={(event)=>setReference(event.target.value)} error={fieldErrors.reference}/>
        {loan&&<>
          <SelectField id="commitment-bank_account_id" label="حساب بانکی" required placeholder="انتخاب" value={bank} options={refs.bankOptions} onChange={(event)=>setBank(event.target.value)} error={fieldErrors.bank_account_id}/>
          <SelectField id="commitment-loan_class" label="طبقه‌بندی تسهیلات" value={loanClass} options={[{value:'short_term',label:'کوتاه‌مدت'},{value:'long_term',label:'بلندمدت'}]} onChange={(event)=>setLoanClass(event.target.value as LoanClass)}/>
        </>}
      </div>
      <TextAreaField id="commitment-evidence" label="مدرک قرارداد" required maxLength={240} value={evidence} onChange={(event)=>setEvidence(event.target.value)} error={fieldErrors.evidence}/>
      {loan&&<section className="grid gap-3">
        <div className="flex flex-wrap justify-between items-center gap-2"><h3 className="font-medium">برنامه اقساط</h3><span className="text-sm text-muted">جمع اصل {principalTotal!==null?formatOrderAmount(principalTotal):'—'}</span></div>
        {rows.map((row,index)=><div key={row.key} className="rounded-panel bg-canvas p-3 grid gap-3">
          <div className="flex items-center justify-between"><span className="text-sm font-medium">قسط {toPersianDigits(String(index+1))}</span>{rows.length>1&&<Button variant="ghost" onClick={()=>setRows(current=>current.filter(item=>item.key!==row.key))}>حذف قسط</Button>}</div>
          <div className="grid gap-3 sm:grid-cols-2">
            <TextField id={index===0?'commitment-installments':`installment-${row.key}-date`} label="سررسید قسط (شمسی)" calendar ltr required value={row.due_date} onChange={(event)=>updateRow(row.key,'due_date',event.target.value)} error={index===0?fieldErrors.installments:undefined}/>
            {([['principal_irr','اصل'],['interest_irr','سود'],['penalty_irr','جریمه']] as const).map(([field,label])=><AmountField key={field} id={`installment-${row.key}-${field}`} label={`${label} (ریال)`} value={row[field]} onValueChange={(value)=>updateRow(row.key,field,value)}/>)}
          </div>
        </div>)}
        <Button variant="secondary" disabled={rows.length>=240} className="justify-self-start" onClick={add}>افزودن قسط</Button>
      </section>}
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
