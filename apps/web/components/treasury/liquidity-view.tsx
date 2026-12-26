'use client';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { CashOutIcon as CashRegisterIcon } from '@solar-icons/react/line-duotone/cash-out';
import { VerifiedCheckIcon as SealCheckIcon } from '@solar-icons/react/line-duotone/verified-check';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { AmountField } from '@/components/ui/amount-field';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { TreasuryRegisterNavigation } from '@/components/treasury/treasury-register-navigation';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows, EmptyState } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { liquidityApi, type CashAccount, type Floor } from '@/lib/api/liquidity';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { CashSummary, Coverage, liquidityLabel, liquidityModules, money } from './liquidity-shared';
import { TreasuryRecord, TreasurySummary } from './treasury-summary';
import { TreasuryEntry } from './treasury-entry';
import { tehranIsoToday } from '@/lib/journal-format';

export function LiquidityView() {
  const iso = useReportDate('as_of');
  return <LiquidityPosition key={iso} iso={iso} />;
}

function LiquidityPosition({ iso }: { iso: string }) {
  const { company:{company_id:id},can } = useCompany();

  const permitted = liquidityModules.every(module=>can(module,'view'));
  const position = useResource(permitted&&iso?`liquidity:${id}:${iso}`:null,signal=>liquidityApi.balances(id,iso!,signal));
  const floor = useResource(`liquidity-floor:${id}`,signal=>liquidityApi.floor(id,signal));
  const [selected, setSelected] = useState<CashAccount | null>(null);
  const [verifying,setVerifying] = useState<CashAccount|null>(null);
  const [editing,setEditing] = useState(false);
  if (verifying && iso) return <VerifyEntry row={verifying} date={iso} onClose={() => setVerifying(null)}
    onSaved={() => { setVerifying(null); position.reload(); }} />;
  return <>
    <PageHeader icon={<WalletIcon size={24}/>} title="وضعیت نقدینگی"/>
    <TreasuryRegisterNavigation current={'liquidity'} />
    <Panel className="flex flex-wrap items-end justify-between gap-3">
      <div className="flex flex-wrap items-center gap-3"><span className="text-sm text-muted">حداقل وجه عملیاتی</span>{floor.loading?'…':floor.error?errorMessage(floor.error):money(floor.data?.floor_irr)} {floor.data&&can('treasury','edit')&&can('company_settings','edit')&&<Button variant="secondary" onClick={()=>setEditing(true)}>ویرایش</Button>}</div>
    </Panel>
    {!permitted?<ErrorState message="برای مشاهده نقدینگی، دسترسی گزارش‌ها، مغایرت‌گیری، بانک و صندوق لازم است."/>:position.loading?<SkeletonRows/>:position.error?<ErrorState message={errorMessage(position.error)} action={<Button onClick={position.reload}>تلاش مجدد</Button>}/>:position.data&&<>
      <CashSummary position={position.data}/><Coverage limits={position.data.coverage_limits}/>
      <Panel className="grid gap-3"><PanelTitle>حساب‌های نقدی</PanelTitle>
      {<Table stickyFirstColumn caption="مانده حساب‌های نقدی"
        statistics={{ metrics: [
          { label: 'تعداد حساب‌ها', kind: 'count', icon: WalletIcon },
          { label: 'حساب‌های بانکی', kind: 'count', icon: BankIcon, group: 'bank_account' },
          { label: 'صندوق‌ها', kind: 'count', icon: CashRegisterIcon, group: 'cash_box' },
          { label: 'ماندهٔ تأییدشده', kind: 'count', icon: SealCheckIcon, group: 'verified' },
        ] }} className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<WalletIcon size={40}/>} title="حساب نقدی یافت نشد"/>}><THead><tr><TH>حساب</TH><TH>مانده (ریال)</TH><TH>وجه مسدود</TH><TH>وضعیت</TH><TH>مغایرت‌گیری</TH><TH>آخرین تأیید و مدرک</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{position.data.accounts.length ? position.data.accounts.map(row=><TR key={row.instrument_id} detail={() => setSelected(row)} statistics={{ groups: [row.kind, row.status] }}><TD>{row.name}<p className="text-xs text-muted">{row.kind==='bank_account'?'بانک':'صندوق'} · {row.currency_code??'—'}</p></TD><TD>{money(row.current_balance_irr)}</TD><TD>{money(row.verification?.restricted_irr)}</TD><TD>{liquidityLabel(row.status)}</TD><TD>{row.reconciliation_status?liquidityLabel(row.reconciliation_status):'—'}</TD><TD>{row.verification? <>{formatDate(row.verification.balance_date)}<p className="text-xs text-muted">{row.verification.evidence}</p></>:'—'}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.name}`} actions={[{ id: 'details', label: 'جزئیات مانده', onSelect: () => setSelected(row) }, ...(iso&&iso<=tehranIsoToday()&&row.current_balance_irr!==null&&row.currency_code==='IRR'&&can('treasury','approve')&&can('payroll','view') ? [{ id: 'approve', label: "تأیید مانده", onSelect: ()=>setVerifying(row) }] : [])]}/></TD></TR>) : null}</tbody></Table>}
      </Panel>
    </>}
    {selected && <Dialog open placement="end" title={selected.name} onClose={() => setSelected(null)}>
      <TreasuryRecord embedded label="ماندهٔ حساب" amount={selected.current_balance_irr} fields={[
        ['نوع حساب', selected.kind === 'bank_account' ? 'بانک' : 'صندوق', 'account'],
        ['ارز', selected.currency_code ?? '—', 'type'],
        ['وضعیت', liquidityLabel(selected.status), 'status'],
        ['مغایرت‌گیری', selected.reconciliation_status ? liquidityLabel(selected.reconciliation_status) : '—', 'review'],
        ...(selected.verification ? [
          ['تاریخ تأیید', formatDate(selected.verification.balance_date), 'date'],
          ['مدرک تأیید', selected.verification.evidence, 'evidence'],
          ['ماندهٔ تأییدشده', money(selected.verification.balance_irr), 'balance'],
          ['وجه مسدود', money(selected.verification.restricted_irr), 'amount'],
        ] as const : []),
      ]} />
    </Dialog>}
    <DialogPresence>{editing&&floor.data&&<FloorDialog floor={floor.data} onClose={()=>setEditing(false)} onSaved={()=>{setEditing(false);floor.reload();}}/>}</DialogPresence>
  </>;
}

function VerifyEntry({row,date,onClose,onSaved}:{row:CashAccount;date:string;onClose:()=>void;onSaved:()=>void}) {
  const {company:{company_id:id}}=useCompany();
  const [balance,setBalance]=useState(row.current_balance_irr??''),[restricted,setRestricted]=useState(row.verification?.restricted_irr??'0'),[evidence,setEvidence]=useState('');
  const validBalance = /^-?\d{1,26}$/.test(balance);
  const validRestricted = /^\d{1,26}$/.test(restricted);
  const exceedsBalance = validBalance && validRestricted && BigInt(restricted) > (BigInt(balance) > 0n ? BigInt(balance) : 0n);
  const usable = validBalance && validRestricted && !exceedsBalance ? (BigInt(balance) - BigInt(restricted)).toString() : null;
  const {busy,fieldErrors,formError,reject,submit}=useFormSubmit('verify-cash'),toast=useToast();
  async function save(){
    const errors:Record<string,string>={};
    if(!validBalance)errors.balance_irr='مانده ریالی معتبر وارد کنید.';
    else if (row.current_balance_irr === null || BigInt(balance) !== BigInt(row.current_balance_irr)) {
      errors.balance_irr = 'مانده باید با دفتر ثبت‌شده در تاریخ انتخابی برابر باشد.';
    }
    if(!validRestricted)errors.restricted_irr='مبلغ ریالی معتبر وارد کنید.';
    else if (exceedsBalance) errors.restricted_irr = 'وجه مسدود نمی‌تواند از ماندهٔ مثبت حساب بیشتر باشد.';
    if(!evidence.trim())errors.evidence='مدرک تأیید را وارد کنید.';
    if(Object.keys(errors).length){reject(errors);return;}
    const result=await submit(()=>liquidityApi.verify(id,row.instrument_id,{balance_date:date,version:row.verification?.balance_date===date?row.verification.version:0,balance_irr:balance,restricted_irr:restricted,evidence:evidence.trim()}));
    if(result){toast.success('مانده تأیید شد.');onSaved();}
  }
  return <TreasuryEntry id="verify-cash" title={`تأیید مانده ${row.name}`} icon={<SealCheckIcon size={24}/>}
    busy={busy} save={save} onClose={onClose} submitLabel="تأیید مانده" summaryLabel="خلاصهٔ مانده"
    summary={<TreasurySummary label="ماندهٔ قابل استفاده" amount={usable} details={[
      ['تاریخ مبنا', formatDate(date)], ['ماندهٔ دفتر', money(row.current_balance_irr)],
    ]} />}>
    <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
    <AmountField id="verify-cash-balance_irr" label="مانده واقعی (ریال)" required value={balance} onValueChange={setBalance} error={fieldErrors.balance_irr}/>
    <AmountField id="verify-cash-restricted_irr" label="وجه مسدود (ریال)" required value={restricted} onValueChange={setRestricted} error={fieldErrors.restricted_irr}/>
    <div className="col-span-full"><TextAreaField id="verify-cash-evidence" label="مرجع مدرک مانده" required value={evidence} onChange={event=>setEvidence(event.target.value)} maxLength={240} error={fieldErrors.evidence}/></div>
    <FormMessage>{formError}</FormMessage>
  </div></TreasuryEntry>;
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
