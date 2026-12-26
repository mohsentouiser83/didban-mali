'use client';
import { ChoiceField } from '@/components/ui/choice-field';

import { useState } from 'react';
import { FxRateFields } from './fx-rate-fields';
import type {FxRate} from '@/lib/api/fx-rates';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { JournalPostingReview } from './journal-posting-review';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { adjustmentApi, type Adjustment, type AdjustmentKind } from '@/lib/api/settlement-adjustments';
import { stageTwoApi } from '@/lib/api/stage-two';
import { tradeReturnsApi } from '@/lib/api/trade-returns';
import { masterApi } from '@/lib/api/master-data';
import type { Journal } from '@/lib/api/journals';
import type { TradeDocument } from '@/lib/api/trade-documents';
import type { OrderKind } from '@/lib/api/trade-orders';
import { positiveRials, scaledCurrency } from '@/lib/settlement-amounts';
import { errorMessage } from '@/lib/api/messages';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

const labels:Record<AdjustmentKind,string>={refund:'استرداد اعتبار',offset:'تهاتر اعتبار',write_off:'حذف مطالبات',allowance:'ذخیره مطالبات مشکوک‌الوصول',release:'برگشت ذخیره مطالبات'};
export function SettlementAdjustmentsPanel({invoice, partyId, kind, onPosted}: {
  invoice: TradeDocument;
  partyId: string;
  kind: OrderKind;
  onPosted: () => void;
}) {
  const { id: invoiceId, branch_id: branchId, document_date: invoiceDate, currency_code: currency } = invoice;
  const {company:{company_id:id},can}=useCompany();
  const records=useResource(`invoice-adjustments:${id}:${invoiceId}`,(signal)=>adjustmentApi.list(id,invoiceId,signal));
  const [adding,setAdding]=useState<AdjustmentKind|null>(null),[selected,setSelected]=useState<Adjustment|null>(null);
  return <Panel className="space-y-3" aria-label="تعدیلات تسویه"><div className="flex justify-between gap-2"><PanelTitle>تعدیلات تسویه</PanelTitle>{can('settlement_adjustments','create')?<div className="flex flex-wrap gap-2">{Object.entries(labels).filter(([value]) => value === 'refund' || value === 'offset' || (kind === 'sale' && (!currency || currency === 'IRR'))).map(([value,label])=><Button key={value} variant="secondary" onClick={()=>setAdding(value as AdjustmentKind)}>{label}</Button>)}</div>:null}</div>
    {records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)}/>:<Table caption="تعدیلات فاکتور" emptyContent={<EmptyState title="تعدیلی ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>نوع</TH><TH>مبلغ</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{records.data?.length ? records.data.map((record)=><TR key={record.id} detail={() => setSelected(record)}><TD>{record.reference}</TD><TD>{labels[record.direction]}</TD><TD>{formatOrderAmount(record.amount_irr)}</TD><TD>{record.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${record.reference}`} actions={[{ id: 'review', label: "بازبینی", onSelect: ()=>setSelected(record) }]}/></TD></TR>) : null}</tbody></Table>}
    <DialogPresence>{adding?<AdjustmentEditor invoiceId={invoiceId} partyId={partyId} direction={adding} currency={currency} onClose={()=>setAdding(null)} onSaved={(row)=>{setAdding(null);setSelected(row);records.reload();}}/>:null}</DialogPresence>
    <DialogPresence>{selected?<AdjustmentReview key={selected.id} record={selected} kind={kind} branchId={branchId} invoiceDate={invoiceDate} currency={currency} onClose={()=>setSelected(null)} onUpdated={(posted)=>{records.reload();if(posted)onPosted();}}/>:null}</DialogPresence>
  </Panel>;
}
function AdjustmentEditor({invoiceId,partyId,direction,onClose,onSaved,currency}:{currency?:string|null;invoiceId:string;partyId:string;direction:AdjustmentKind;onClose:()=>void;onSaved:(row:Adjustment)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [amount,setAmount]=useState(''),[reference,setReference]=useState(''),[original,setOriginal]=useState('');
  const foreign=Boolean(currency&&currency!=='IRR');
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('adjustment');
  async function save() {
    const originalAmount = foreign ? parseOrderDecimal(original, true) : null;
    const errors: Record<string, string> = {};
    if (!positiveRials(amount)) errors.amount_irr = 'مبلغ مثبت ریالی بدون اعشار وارد کنید.';
    if (foreign && (!originalAmount || originalAmount === '0')) errors.original_amount = 'مبلغ ارزی مثبت با حداکثر ۱۰ رقم اعشار وارد کنید.';
    if (!reference.trim()) errors.reference = 'مرجع تعدیل را وارد کنید.';
    if (Object.keys(errors).length) return reject(errors);
    const result = await submit(() => adjustmentApi.create(id, {
      direction, counterparty_id: partyId, source_invoice_id: invoiceId,
      amount_irr: amount, reference: reference.trim(), ...(foreign ? { original_amount: originalAmount } : {}),
    }));
    if (result) onSaved(result);
  }
  return <Dialog open title={labels[direction]} onClose={()=>{if(!busy)onClose();}} headerActions={<Button busy={busy} onClick={()=>void save()}>ثبت پیش‌نویس</Button>}><div className="space-y-3"><AmountField id="adjustment-amount_irr" label="مبلغ (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr}/>{foreign?<AmountField id="adjustment-original_amount" label={`مبلغ (${currency})`} required value={original} onValueChange={setOriginal} error={fieldErrors.original_amount}/>:null}<TextField id="adjustment-reference" label="مرجع" required maxLength={120} value={reference} onChange={(e)=>setReference(e.target.value)} error={fieldErrors.reference}/><FormMessage>{formError}</FormMessage></div></Dialog>;
}
function AdjustmentReview({record,kind,onClose,onUpdated,currency,branchId,invoiceDate}:{branchId:string|null;invoiceDate:string;currency?:string|null;record:Adjustment;kind:OrderKind;onClose:()=>void;onUpdated:(posted:boolean)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [date,setDate]=useState(() => journalDateInput(invoiceDate)),[evidence,setEvidence]=useState(''),[source,setSource]=useState(''),[target,setTarget]=useState(''),[instrument,setInstrument]=useState(''),[instrumentKind,setInstrumentKind]=useState<'cash_box'|'bank_account'>('cash_box');
  const [draft,setDraft]=useState<Journal|null>(null);
  const [refundRate,setRefundRate]=useState<FxRate|null>(null);
  const [dirty,setDirty]=useState(false);
  const previous=useResource(record.journal_id && can('journals','view') ?`adjustment-review:${id}:${record.id}`:null,(signal)=>adjustmentApi.review(id,record.id,signal));
  const credit=record.direction==='refund'||record.direction==='offset';
  const returns=useResource(credit && record.status !== 'posted' ?`adjustment-returns:${id}:${record.source_invoice_id}`:null,(signal)=>tradeReturnsApi.list(id,kind,record.source_invoice_id,signal));
  const iso=journalDateToIso(date);
  const foreign=Boolean(record.original_amount&&currency&&currency!=="IRR");
  const balance=useResource(foreign&&source&&iso?`foreign-return-claim:${id}:${source}:${iso}`:null,signal=>tradeReturnsApi.foreignCredit(id,kind,source,iso!,signal));
  const targets=useResource(record.status !== 'posted' && record.direction==='offset' && iso ?`adjustment-targets:${id}:${record.counterparty_id}:${iso}`:null,(signal)=>stageTwoApi.openItems(id,kind==='sale'?'receipt':'payment',new URLSearchParams({as_of:iso!,counterparty_id:record.counterparty_id}),signal));
  const instruments=useResource(record.status !== 'posted' && record.direction==='refund' && can(instrumentKind === 'cash_box' ? 'cashboxes' : 'bank_accounts','view') ? `adjustment-instrument:${id}:${instrumentKind}`:null,(signal)=>masterApi.list(id,instrumentKind,signal));
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('adjustment-review', {
    amount_irr: record.direction === 'offset' ? 'target_invoice_id' : credit ? 'source_return_id' : 'amount_irr',
    original_amount: 'source_return_id',
    instrument_kind: 'instrument_id',
  });
  const journal=draft??previous.data?.journal;
  const eligibleReturns = (returns.data ?? []).filter(row => row.status === 'posted' && iso && row.document_date <= iso &&
    (foreign ? Boolean(row.credit_original_amount) : BigInt((kind === 'sale' ? row.customer_credit_irr : row.supplier_claim_irr) ?? '0') >= BigInt(record.amount_irr)));
  const eligibleTargets = (targets.data ?? []).filter(row => row.invoice_id !== record.source_invoice_id &&
    row.branch_id === branchId && row.order_id && (row.currency_code ?? 'IRR') === (currency || 'IRR') &&
    (foreign ? row.open_original_amount && scaledCurrency(row.open_original_amount) >= scaledCurrency(record.original_amount!)
      : BigInt(row.open_irr) >= BigInt(record.amount_irr)));
  const eligibleInstruments = (instruments.data ?? []).filter(row => row.is_active &&
    (!row.branch_id || row.branch_id === branchId) && row.currency_code === (currency || 'IRR'));
  const foreignRefund = foreign && record.direction === 'refund';
  const unavailable = returns.error || targets.error || instruments.error || balance.error;
  const loading = returns.loading || targets.loading || instruments.loading || balance.loading || previous.loading;
  const canPrepare = journal?.status !== 'posted' && record.status !== 'posted' && can('settlement_adjustments','create') &&
    can('journals','create') && (!foreignRefund || can('treasury','create'));
  const canPost = can('settlement_adjustments','approve') && can('journals','approve') && can('journals','post') &&
    (!foreignRefund || can('treasury','approve'));

  async function prepare() {
    const errors: Record<string, string> = {};
    if (!iso || iso < invoiceDate) errors.document_date = 'تاریخ تعدیل باید در تاریخ فاکتور یا پس از آن باشد.';
    if (credit && !eligibleReturns.some(row => row.id === source)) errors.source_return_id = 'برگشت قطعی دارای اعتبار را انتخاب کنید.';
    if (record.direction === 'offset' && !eligibleTargets.some(row => row.invoice_id === target)) errors.target_invoice_id = 'فاکتور باز همین شعبه و ارز را انتخاب کنید.';
    if (record.direction === 'refund' && !eligibleInstruments.some(row => row.id === instrument)) errors.instrument_id = 'حساب متناسب با شعبه و ارز را انتخاب کنید.';
    if (foreign && balance.data && scaledCurrency(balance.data.open_original_amount) < scaledCurrency(record.original_amount!)) {
      errors.source_return_id = 'مبلغ ارزی تعدیل از اعتبار باقی‌ماندهٔ برگشت بیشتر است.';
    }
    if (!evidence.trim()) errors.evidence = 'مدرک تعدیل را وارد کنید.';
    if (!iso || Object.keys(errors).length) return reject(errors);
    const result = await submit(() => adjustmentApi.prepare(id, record.id, {
      version: record.version, document_date: iso, evidence: evidence.trim(),
      source_return_id: source || null, target_invoice_id: target || null,
      instrument_kind: record.direction === 'refund' ? instrumentKind : null, instrument_id: instrument || null,
      ...(refundRate ? { refund_rate_date: refundRate.effective_date, refund_rate_version: refundRate.version,
        refund_rate_irr: refundRate.rate_irr, refund_rate_source: refundRate.source } : {}),
    }));
    if (result) { setDraft(result.journal); setDirty(false); onUpdated(false); }
  }
  return <Dialog open placement="end" title={record.reference} onClose={()=>{if(!busy)onClose();}}
    headerActions={canPrepare && <Button busy={busy} disabled={loading || Boolean(unavailable)} variant="secondary" onClick={()=>void prepare()}>آماده‌سازی سند</Button>}><div className="space-y-3"><p>{labels[record.direction]} · {formatOrderAmount(record.amount_irr)} {record.original_amount&&currency?<span>· {formatOrderQuantity(record.original_amount)} <bdi>{currency}</bdi></span>:null}</p>
    {previous.loading?<SkeletonRows/>:previous.error?<FormMessage>{errorMessage(previous.error)}</FormMessage>:null}
    {Boolean(unavailable) && <FormMessage>{errorMessage(unavailable)}</FormMessage>}
    {canPrepare?<>
      <TextField id="adjustment-review-document_date" label="تاریخ (شمسی)" calendar required ltr value={date} onChange={(e)=>{setDate(e.target.value);setRefundRate(null);setDirty(true);}} error={fieldErrors.document_date}/>
      {credit?<SelectField id="adjustment-review-source_return_id" label="برگشت منبع اعتبار" required value={source} placeholder="انتخاب" options={eligibleReturns.map((row)=>({value:row.id,label:row.reference}))} onChange={(e)=>{setSource(e.target.value);setDirty(true);}} error={fieldErrors.source_return_id}/>:null}
      {record.direction==='offset'?<SelectField id="adjustment-review-target_invoice_id" label="فاکتور مقصد" required value={target} placeholder="انتخاب" options={eligibleTargets.map((row)=>({value:row.invoice_id,label:`${row.invoice_reference} · ${formatOrderAmount(row.open_irr)}`}))} onChange={(e)=>{setTarget(e.target.value);setDirty(true);}} error={fieldErrors.target_invoice_id}/>:null}
      {record.direction==='refund'?<><ChoiceField label="نوع حساب" value={instrumentKind} options={[{value:"cash_box",label:"صندوق"},{value:"bank_account",label:"بانک"}]} onChange={value=>{setInstrumentKind(value);setInstrument("");setDirty(true);}}/><SelectField id="adjustment-review-instrument_id" label="حساب تسویه" required value={instrument} placeholder="انتخاب" options={eligibleInstruments.map((row)=>({value:row.id,label:row.name}))} onChange={(e)=>{setInstrument(e.target.value);setDirty(true);}} error={fieldErrors.instrument_id}/></>:null}
      {balance.data?<p className="text-sm">مانده طلب {formatOrderQuantity(balance.data.open_original_amount)} <bdi>{balance.data.currency_code}</bdi> · {formatOrderAmount(balance.data.open_irr)}</p>:null}
      {foreign&&currency&&record.direction==="refund"?<FxRateFields prefix="adjustment-review" fixedCurrency optionalRate rateField="refund_rate_version" rateLabel="نسخه نرخ استرداد" rateError={fieldErrors.refund_rate_version} currency={currency} rate={refundRate} setCurrency={()=>{}} setRate={value=>{setRefundRate(value);setDirty(true);}} date={iso}/>:null}
      <TextField id="adjustment-review-evidence" label="مدرک تعدیل" required maxLength={500} value={evidence} onChange={(e)=>{setEvidence(e.target.value);setDirty(true);}} error={fieldErrors.evidence}/>
    </>:null}
    {journal?<><JournalPostingReview journal={journal}/>{journal.status==='draft'&&canPost?<Button busy={busy} disabled={dirty} onClick={async()=>{const result=await submit(()=>adjustmentApi.post(id,record.id,journal));if(result){setDraft(result.journal);onUpdated(true);}}}>تأیید نسخه و ثبت قطعی</Button>:null}</>:null}
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
