'use client';
import { WalletIcon } from '@phosphor-icons/react/dist/csr/Wallet';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Button, ButtonLink } from '@/components/ui/button';
import { AmountField } from '@/components/ui/amount-field';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField, TextAreaField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows, EmptyState } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { liquidityApi, type CashAccount, type Floor } from '@/lib/api/liquidity';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { CashSummary, Coverage, liquidityLabel, liquidityModules, money } from './liquidity-shared';

export function LiquidityView() {
  const { company:{company_id:id},can } = useCompany();
  const params = useSearchParams();
  const [date,setDate] = useState(()=>journalDateInput(params.get('as_of')??undefined));
  const iso = journalDateToIso(date);
  const permitted = liquidityModules.every(module=>can(module,'view'));
  const position = useResource(permitted&&iso?`liquidity:${id}:${iso}`:null,signal=>liquidityApi.balances(id,iso!,signal));
  const floor = useResource(`liquidity-floor:${id}`,signal=>liquidityApi.floor(id,signal));
  const [verifying,setVerifying] = useState<CashAccount|null>(null);
  const [editing,setEditing] = useState(false);
  const base = `/companies/${id}/treasury`;
  return <>
    <PageHeader icon={<WalletIcon size={24}/>} title="وضعیت نقدینگی" actions={<>{iso&&can('reports','view')&&<ButtonLink href={`/companies/${id}/reports/financial-review?view=readiness&as_of=${iso}`}>آمادگی داده‌ها</ButtonLink>}{permitted&&<ButtonLink href={`${base}/liquidity/forecast`}>پیش‌بینی ۳۰ روزه</ButtonLink>}</>}/>
    <Panel className="flex flex-wrap items-end justify-between gap-3">
      <TextField id="liquidity-date" label="تاریخ مبنا (شمسی)" calendar ltr value={date} onChange={event=>setDate(event.target.value)} error={!iso?'تاریخ معتبر وارد کنید.':undefined}/>
      <div className="flex flex-wrap items-center gap-3"><span className="text-sm text-muted">حداقل وجه عملیاتی</span>{floor.loading?'…':floor.error?errorMessage(floor.error):money(floor.data?.floor_irr)} {floor.data&&can('treasury','edit')&&can('company_settings','edit')&&<Button variant="secondary" onClick={()=>setEditing(true)}>ویرایش</Button>}</div>
    </Panel>
    {!permitted?<ErrorState message="برای مشاهده نقدینگی، دسترسی گزارش‌ها، مغایرت‌گیری، بانک و صندوق لازم است."/>:position.loading?<SkeletonRows/>:position.error?<ErrorState message={errorMessage(position.error)} action={<Button onClick={position.reload}>تلاش مجدد</Button>}/>:position.data&&<>
      <CashSummary position={position.data}/><Coverage limits={position.data.coverage_limits}/>
      <Panel className="grid gap-3"><PanelTitle>حساب‌های نقدی</PanelTitle>
      {<Table stickyFirstColumn caption="مانده حساب‌های نقدی" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<WalletIcon size={40} weight="duotone"/>} title="حساب نقدی یافت نشد"/>}><THead><tr><TH>حساب</TH><TH>مانده (ریال)</TH><TH>وجه مسدود</TH><TH>وضعیت</TH><TH>مغایرت‌گیری</TH><TH>آخرین تأیید و مدرک</TH><TH>عملیات</TH></tr></THead><tbody>{position.data.accounts.length ? position.data.accounts.map(row=><TR key={row.instrument_id}><TD>{row.name}<p className="text-xs text-muted">{row.kind==='bank_account'?'بانک':'صندوق'} · {row.currency_code??'—'}</p></TD><TD>{money(row.current_balance_irr)}</TD><TD>{money(row.verification?.restricted_irr)}</TD><TD>{liquidityLabel(row.status)}</TD><TD>{row.reconciliation_status?liquidityLabel(row.reconciliation_status):'—'}</TD><TD>{row.verification? <>{formatDate(row.verification.balance_date)}<p className="text-xs text-muted">{row.verification.evidence}</p></>:'—'}</TD><TD>{iso&&row.currency_code==='IRR'&&can('treasury','approve')&&can('payroll','view')&&<Button variant="secondary" onClick={()=>setVerifying(row)}>تأیید مانده</Button>}</TD></TR>) : null}</tbody></Table>}
      </Panel>
    </>}
    <DialogPresence>{verifying&&iso&&<VerifyDialog row={verifying} date={iso} onClose={()=>setVerifying(null)} onSaved={()=>{setVerifying(null);position.reload();}}/>}</DialogPresence>
    <DialogPresence>{editing&&floor.data&&<FloorDialog floor={floor.data} onClose={()=>setEditing(false)} onSaved={()=>{setEditing(false);floor.reload();}}/>}</DialogPresence>
  </>;
}

function VerifyDialog({row,date,onClose,onSaved}:{row:CashAccount;date:string;onClose:()=>void;onSaved:()=>void}) {
  const {company:{company_id:id}}=useCompany();
  const [balance,setBalance]=useState(row.current_balance_irr??''),[restricted,setRestricted]=useState(row.verification?.restricted_irr??'0'),[evidence,setEvidence]=useState('');
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('verify-cash'),toast=useToast();
  async function save(){
    const errors:Record<string,string>={};
    if(!/^-?\d{1,26}$/.test(balance))errors.balance_irr='مانده ریالی معتبر وارد کنید.';
    if(!/^\d{1,26}$/.test(restricted))errors.restricted_irr='مبلغ ریالی معتبر وارد کنید.';
    if(!evidence.trim())errors.evidence='مدرک تأیید را وارد کنید.';
    if(Object.keys(errors).length){reject(errors);return;}
    const result=await submit(()=>liquidityApi.verify(id,row.instrument_id,{balance_date:date,version:row.verification?.balance_date===date?row.verification.version:0,balance_irr:balance,restricted_irr:restricted,evidence:evidence.trim()}));
    if(result){toast.success('مانده تأیید شد.');onSaved();}
  }
  return <Dialog open title={`تأیید مانده ${row.name}`} description={formatDate(date)} onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={save}>تأیید مانده</Button>}><div className="grid gap-3">
    <AmountField id="verify-cash-balance_irr" label="مانده واقعی (ریال)" required value={balance} onValueChange={setBalance} error={fieldErrors.balance_irr}/>
    <AmountField id="verify-cash-restricted_irr" label="وجه مسدود (ریال)" required value={restricted} onValueChange={setRestricted} error={fieldErrors.restricted_irr}/>
    <TextAreaField id="verify-cash-evidence" label="مرجع مدرک مانده" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={fieldErrors.evidence}/>
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
function FloorDialog({floor,onClose,onSaved}:{floor:Floor;onClose:()=>void;onSaved:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const [amount,setAmount]=useState(floor.floor_irr??'');
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('floor-cash'),toast=useToast();
  async function save(){
    if(amount&&!/^\d{1,26}$/.test(amount)){reject({floor_irr:'مبلغ ریالی معتبر وارد کنید.'});return;}
    const result=await submit(()=>liquidityApi.setFloor(id,{version:floor.version,floor_irr:amount||null}));
    if(result){toast.success('حداقل وجه عملیاتی ذخیره شد.');onSaved();}
  }
  return <Dialog open title="حداقل وجه عملیاتی" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={save}>ذخیره</Button>}><div className="grid gap-3"><AmountField id="floor-cash-floor_irr" label="حداقل وجه (ریال)" hint="برای حذف حداقل، فیلد را خالی بگذارید." value={amount} onValueChange={setAmount} error={fieldErrors.floor_irr}/><FormMessage>{formError}</FormMessage></div></Dialog>;
}
