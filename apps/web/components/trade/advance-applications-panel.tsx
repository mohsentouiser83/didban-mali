'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, SkeletonRows, ErrorState } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { DocumentEntryFields } from '@/components/ui/document-entry';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { settlementsApi, type Settlement, type AdvanceApplication } from '@/lib/api/settlements';
import { stageTwoApi, type OpenItem } from '@/lib/api/stage-two';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso, tehranIsoToday } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { positiveRials, scaledCurrency } from '@/lib/settlement-amounts';
import { LinkedCostJournalReviews } from './linked-cost-journal-reviews';
import { JournalPostingReview } from './journal-posting-review';

function amountError(amount: string, settlement: Settlement, invoice?: OpenItem) {
  if (!positiveRials(amount)) return 'مبلغ باید عدد صحیح مثبت با حداکثر ۲۴ رقم باشد.';
  const rials = BigInt(amount);
  if (rials > BigInt(settlement.remaining_advance_irr ?? '0')) return 'مبلغ از ماندهٔ پیش‌پرداخت یا پیش‌دریافت بیشتر است.';
  if (!invoice) return;
  if (!settlement.currency_code) {
    if (rials > BigInt(invoice.open_irr)) return 'مبلغ از ماندهٔ فاکتور بیشتر است.';
    return;
  }
  if (!settlement.settlement_rate_irr || !invoice.open_original_amount || !invoice.carrying_rate_irr) {
    return 'ماندهٔ ارزی یا نرخ ثبت‌شده در دسترس نیست.';
  }
  const rate = scaledCurrency(settlement.settlement_rate_irr);
  const scale = 10n ** 20n;
  if (rate <= 0n || (rials * scale) % rate !== 0n) return 'مبلغ با نرخ پیش‌پرداخت یا پیش‌دریافت به مقدار ارزی دقیق تبدیل نمی‌شود.';
  const original = rials * scale / rate;
  const reduction = original * scaledCurrency(invoice.carrying_rate_irr);
  if (reduction % scale !== 0n) return 'کاهش ماندهٔ فاکتور باید به ریال کامل باشد.';
  if (original > scaledCurrency(invoice.open_original_amount) || reduction / scale > BigInt(invoice.open_irr)) {
    return 'مبلغ از ماندهٔ فاکتور بیشتر است.';
  }
}

export function AdvanceApplicationsPanel({ settlement, onUpdated }: {
  settlement: Settlement;
  onUpdated: (item: Settlement) => void;
}) {
  const {company:{company_id:id},can}=useCompany();
  const [date, setDate] = useState(() => journalDateInput(
    settlement.settlement_date > tehranIsoToday() ? settlement.settlement_date : undefined,
  ));
  const [invoice, setInvoice] = useState('');
  const [amount, setAmount] = useState('');
  const [evidence, setEvidence] = useState('');
  const [selected, setSelected] = useState<AdvanceApplication | null>(null);
  const history=useResource(`advance-appl:${id}:${settlement.id}`, signal =>
    settlementsApi.advances(id, settlement.direction, settlement.id, signal));
  const iso = journalDateToIso(date);
  const validDate = iso && iso >= settlement.settlement_date;
  const purchaseFx = settlement.direction === 'payment' && Boolean(settlement.currency_code);
  const requiresReclassification = (invoice?: OpenItem) => Boolean(settlement.currency_code &&
    invoice?.carrying_rate_irr && settlement.settlement_rate_irr &&
    scaledCurrency(invoice.carrying_rate_irr) !== scaledCurrency(settlement.settlement_rate_irr));
  const canPrepare = BigInt(settlement.remaining_advance_irr ?? '0') > 0n &&
    can('advance_applications','create') && can('journals','create');
  const invoices = useResource(validDate && canPrepare ? `advance-invoices:${id}:${settlement.id}:${iso}` : null, signal =>
    stageTwoApi.openItems(id, settlement.direction, new URLSearchParams({as_of:iso!,counterparty_id:settlement.counterparty_id}), signal));
  const orderId = settlement.purchase_order_id ?? settlement.sales_order_id;
  const eligibleInvoices = (invoices.data ?? []).filter(row =>
    row.order_id && row.order_id === orderId && row.branch_id === settlement.branch_id &&
    (row.currency_code ?? 'IRR') === (settlement.currency_code ?? 'IRR') &&
    row.invoice_date <= (iso ?? '') && BigInt(row.open_irr) > 0n);
  const key = useTradeDraftRequestKey();
  const {busy,formError,fieldErrors,submit,reject,clearErrors} = useFormSubmit('advance-application');

  async function prepare() {
    const target = eligibleInvoices.find(row => row.invoice_id === invoice);
    const errors: Record<string, string> = {};
    if (!validDate) errors.document_date = 'تاریخ اعمال باید در تاریخ تسویه یا پس از آن باشد.';
    if (!target) errors.invoice_id = 'فاکتور باز همین سفارش و شعبه را انتخاب کنید.';
    if (requiresReclassification(target)) {
      if (purchaseFx && (!can('inventory', 'view') || !can('inventory', 'create'))) errors.invoice_id = 'برای تعدیل بهای خرید، دسترسی ثبت و مشاهدهٔ انبار لازم است.';
      if (!purchaseFx && !can('sales', 'create')) errors.invoice_id = 'برای تعدیل فروش، دسترسی ثبت فروش لازم است.';
      if (!purchaseFx && target?.invoice_date !== iso) errors.document_date = 'در صورت تفاوت نرخ‌ها، تاریخ اعمال باید با تاریخ فاکتور فروش یکسان باشد.';
    }
    const problem = amountError(amount, settlement, target);
    if (problem) errors.amount_irr = problem;
    if (!evidence.trim()) errors.evidence = 'مدرک اعمال را وارد کنید.';
    if (!iso || Object.keys(errors).length) return reject(errors);
    const body = { invoice_id: invoice, document_date: iso, amount_irr: amount, evidence: evidence.trim() };
    const result = await submit(() => settlementsApi.applyAdvance(id, settlement.direction, settlement.id, body, key(body)));
    if (result) {
      setSelected(result);
      history.reload();
    }
  }

  async function post() {
    if (!selected) return;
    const result = await submit(() => settlementsApi.postAdvance(id, settlement.direction, settlement.id, selected));
    if (!result) return;
    setSelected(result);
    history.reload();
    invoices.reload();
    setInvoice('');
    setAmount('');
    setEvidence('');
    const fresh = await submit(() => settlementsApi.get(id, settlement.direction, settlement.id));
    if (fresh) onUpdated(fresh);
  }

  const canPost = can('advance_applications','approve') && can('journals','approve') && can('journals','post') &&
    (!selected?.invoice_reduction_irr || (purchaseFx ? can('inventory','view') && can('inventory','approve') : can('sales','approve')));
  return <section className="space-y-3 rounded-control border border-border p-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-medium">اعمال پیش‌پرداخت یا پیش‌دریافت</h3>
      {canPrepare && <Button busy={busy} disabled={invoices.loading || Boolean(invoices.error)} onClick={prepare}>آماده‌سازی سند اعمال</Button>}
    </div>
    <p>ماندهٔ پیش‌پرداخت یا پیش‌دریافت {settlement.remaining_advance_irr == null ? 'نامشخص' : formatOrderAmount(settlement.remaining_advance_irr)}</p>
    {history.loading ? <SkeletonRows/> : history.error ? <ErrorState message={errorMessage(history.error)}/> :
      <Table caption="سوابق اعمال پیش‌دریافت و پیش‌پرداخت" emptyContent={<EmptyState title="پیش‌پرداخت یا پیش‌دریافتی اعمال نشده است." />}>
        <THead><tr><TH>تاریخ</TH><TH>مبلغ</TH><TH>وضعیت</TH><TH>بازبینی</TH></tr></THead>
        <tbody>{history.data?.map(row => {
          const review = () => { clearErrors(); setSelected(row); };
          return <TR key={row.id} detail={review}>
            <TD>{formatDate(row.document_date)}</TD><TD>{formatOrderAmount(row.amount_irr)}</TD>
            <TD>{row.journal.status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'}</TD>
            <TD><Button variant="ghost" onClick={review}>بازبینی</Button></TD>
          </TR>;
        })}</tbody>
      </Table>}
    {canPrepare && <DocumentEntryFields>
      <TextField id="advance-application-document_date" label="تاریخ اعمال (شمسی)" calendar required ltr value={date}
        onChange={event => { setDate(event.target.value); setInvoice(''); }} error={fieldErrors.document_date}/>
      <SelectField id="advance-application-invoice_id" label="فاکتور مقصد" required value={invoice} placeholder="انتخاب"
        options={eligibleInvoices.map(row => ({value:row.invoice_id,label:`${row.invoice_reference} · ${formatOrderAmount(row.open_irr)}`}))}
        onChange={event => setInvoice(event.target.value)} error={fieldErrors.invoice_id}/>
      <AmountField id="advance-application-amount_irr" label="مبلغ اعمال (ریال)" required value={amount}
        onValueChange={setAmount} error={fieldErrors.amount_irr}/>
      <TextField id="advance-application-evidence" label="مدرک اعمال" required maxLength={240} value={evidence}
        onChange={event => setEvidence(event.target.value)} error={fieldErrors.evidence}/>
    </DocumentEntryFields>}
    {selected && <>
      <JournalPostingReview journal={selected.journal}/>
      {selected.linked_cost_journals?.length ? <LinkedCostJournalReviews rows={selected.linked_cost_journals}/> : null}
      {selected.journal.status === 'draft' && canPost && <Button busy={busy} onClick={post}>تأیید نسخه و ثبت قطعی اعمال</Button>}
    </>}
    {Boolean(invoices.error) && <ErrorState message={errorMessage(invoices.error)}/>}
    <FormMessage>{formError}</FormMessage>
  </section>;
}
