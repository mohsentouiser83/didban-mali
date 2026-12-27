'use client';
import { detailIcon } from '@/components/ui/detail';

import { TradeDocumentDetail } from './trade-document-detail';

import { useState } from 'react';
import { FxRateFields } from './fx-rate-fields';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { TextField, FormMessage } from '@/components/ui/field';
import { AmountField } from '@/components/ui/amount-field';
import { ReferenceField } from './reference-field';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows, EmptyState } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useServiceInvoiceDraft } from '@/hooks/use-service-invoice-draft';
import { DocumentEntryLayout, DocumentEntryLines } from '@/components/ui/document-entry';
import { InvoiceLine, InvoiceSummary, InvoiceTotals, type InvoiceLayout } from './invoice-entry';
import { toPersianDigits } from '@/lib/format';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { purchaseInvoicePostingApi, tradeDocumentsApi, type TradeDocumentScope } from '@/lib/api/trade-documents';
import { errorMessage } from '@/lib/api/messages';
import { journalDateToIso } from '@/lib/journal-format';
import { parseOrderDecimal } from '@/lib/trade-orders';
import { PurchaseInvoicePostingReview } from './purchase-invoice-posting-review';
import { orderIcons } from './order-icons';
import { ConfirmDialog, Dialog, DialogPresence } from '@/components/ui/dialog';
import { DocumentReturnsPanel } from './document-returns-panel';
import { SettlementAdjustmentsPanel } from './settlement-adjustments-panel';
import { InvoiceVatPanel } from '@/components/tax/invoice-vat-panel';
import { orderLineLimit, useTradeOrder } from '@/hooks/use-trade-orders';

export function ServiceInvoiceEditor({ onBusy, layout }: { onBusy: (busy: boolean) => void; layout: InvoiceLayout }) {
  const { company: { company_id: id }, can } = useCompany();
  const draft = useServiceInvoiceDraft(onBusy);
  const { busy, fieldErrors, lines, services, currency, treatment, failure } = draft;
  const prefix = 'service-invoice';
  if (draft.loading) return <DocumentEntryLayout {...layout}><SkeletonRows /></DocumentEntryLayout>;
  if (failure) return <DocumentEntryLayout {...layout}><ErrorState message={errorMessage(failure.error)}
    action={<Button onClick={failure.reload}>تلاش مجدد</Button>} /></DocumentEntryLayout>;
  if (!services.length || !draft.parties?.length || !draft.allowedAccounts.length || (draft.branchRequired && !draft.branchOptions.length)) {
    return <DocumentEntryLayout {...layout}>
      <EmptyState title="اطلاعات لازم برای ثبت فاکتور خدمات آماده نیست." description={[
        !services.length && 'خدمتی تعریف نشده است.',
        !draft.parties?.length && 'تأمین‌کننده‌ای در دسترس نیست.',
        !draft.allowedAccounts.length && 'حساب معین مناسب خدمات در دسترس نیست.',
        draft.branchRequired && !draft.branchOptions.length && 'شعبهٔ فعالی در دسترس نیست.',
      ].filter(Boolean).join(' ')}
        action={!services.length && can('items', 'create') ? <ButtonLink href={`/companies/${id}/settings/master-data/item`}>تعریف خدمت</ButtonLink> : undefined} />
    </DocumentEntryLayout>;
  }
  const vat = treatment === 'none' ? '0' : treatment ? parseOrderDecimal(draft.vat, Boolean(currency)) : null;
  return <DocumentEntryLayout {...layout} summary={<InvoiceTotals subtotal={draft.subtotal} currency={currency} vat={vat} />}
    form={{ id: prefix + '-form', busy, onSubmit: event => {
    event.preventDefault();
    if (!busy) void draft.save();
  } }}>
    <InvoiceSummary date={draft.date} prefix={prefix}
      onDate={draft.changeDate} error={fieldErrors.document_date} disabled={busy}>
      <ReferenceField id={prefix + '-supplier_id'} label="تأمین‌کننده" required value={draft.supplier} placeholder="انتخاب"
        kind="counterparty" records={draft.parties} disabled={busy}
        onChange={event => draft.setSupplier(event.target.value)} error={fieldErrors.supplier_id} />
      <SelectField id={prefix + '-branch_id'} label="شعبه" required={draft.branchRequired} value={draft.branch}
        placeholder="انتخاب" disabled={busy} options={[
          ...(!draft.branchRequired ? [{ value: '', label: 'شعبه مرکزی' }] : []),
          ...draft.branchOptions.map(row => ({ value: row.id, label: row.name })),
        ]} onChange={event => draft.setBranch(event.target.value)} error={fieldErrors.branch_id} />
      <TextField id={prefix + '-invoice_reference'} label="مرجع فاکتور فروشنده" required value={draft.reference}
        maxLength={120} disabled={busy} onChange={event => draft.setReference(event.target.value)} error={fieldErrors.invoice_reference} />
      <TextField id={prefix + '-due_date'} label="سررسید" calendar value={draft.due}
        disabled={busy} onChange={event => draft.setDue(event.target.value)} error={fieldErrors.due_date} />
      <FxRateFields prefix={prefix} rateError={fieldErrors.rate_version} currency={currency} rate={draft.rate}
        setCurrency={draft.changeCurrency} setRate={draft.setRate} date={journalDateToIso(draft.date)} inSummary disabled={busy} />
    </InvoiceSummary>
    <DocumentEntryLines id={prefix + '-lines'} title={`اقلام خدمات (${toPersianDigits(String(lines.length))})`}
      error={fieldErrors.lines} add={{ label: 'افزودن خدمت', disabled: busy || lines.length >= orderLineLimit, onClick: draft.addLine }}>
      {lines.map((line, index) => <InvoiceLine key={line.key} prefix={prefix} index={index} service
        item={line.item_id} items={services} quantity={line.quantity} price={line.unit_price_irr} currency={currency}
        busy={busy} errors={fieldErrors} onItem={id => draft.update(index, 'item_id', id)}
        onQuantity={value => draft.update(index, 'quantity', value)} onPrice={value => draft.update(index, 'unit_price_irr', value)}
        onRemove={lines.length > 1 ? () => draft.removeLine(index) : undefined}
        extra={<SelectField id={`${prefix}-lines.${index}.account_id`} label="حساب معین" required
          value={line.account_id} placeholder="انتخاب" disabled={busy}
          options={draft.allowedAccounts.map(row => ({ value: row.id, label: `${row.code} · ${row.title}` }))}
          onChange={event => draft.update(index, 'account_id', event.target.value)}
          error={fieldErrors[`lines.${index}.account_id`] || fieldErrors.service_account_id} />} />)}
    </DocumentEntryLines>
    <Panel className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3" aria-label="مالیات بر ارزش افزوده">
      <SelectField id={prefix + '-treatment'} label="وضعیت ارزش افزوده" required value={treatment}
        placeholder="انتخاب وضعیت" disabled={busy} options={[
          { value: 'none', label: 'بدون ارزش افزوده' }, { value: 'recoverable', label: 'قابل بازیافت' },
          { value: 'nonrecoverable', label: 'غیرقابل بازیافت' },
        ]} onChange={event => draft.setTreatment(event.target.value)} error={fieldErrors.treatment} />
      {treatment && treatment !== 'none' && <AmountField id={prefix + '-' + draft.vatField} required
        label={`مالیات ارزش افزوده (${currency || 'ریال'})`} value={draft.vat} onValueChange={draft.setVat}
        disabled={busy} error={fieldErrors.expected_vat_original || fieldErrors.expected_vat_irr} />}
      <TextField id={prefix + '-vat_basis'} label="مبنای مالیاتی" required value={draft.basis}
        maxLength={240} disabled={busy} onChange={event => draft.setBasis(event.target.value)} error={fieldErrors.vat_basis} />
    </Panel>
    <FormMessage>{draft.formError}</FormMessage>
  </DocumentEntryLayout>;
}

export function ServiceInvoiceDetail({orderId,invoiceId}:{orderId:string;invoiceId:string}) {
  const {company:{company_id:id},can}=useCompany();
  const router = useRouter();
  const scope: TradeDocumentScope={companyId:id,orderId,kind:'purchase',documentType:'invoice'};
  const document=useResource(`service-document:${id}:${orderId}:${invoiceId}`,signal=>tradeDocumentsApi.get(scope,invoiceId,signal));
  const order=useTradeOrder('purchase',orderId);
  const resource=useResource(can('journals','view')?`service-invoice:${id}:${orderId}:${invoiceId}`:null,signal=>purchaseInvoicePostingApi.get(scope,invoiceId,signal));
  const posting=resource.data;
  const invoice=document.data;
  const [confirm,setConfirm]=useState(false);
  const [withdrawing,setWithdrawing]=useState(false);
  const [reason,setReason]=useState('');
  const {busy,submit,formError}=useFormSubmit('service-post');
  const withdrawal=useFormSubmit('service-withdraw');
  const [revision,setRevision]=useState(0);
  function refresh(){resource.reload();document.reload();setRevision(current=>current+1);}
  async function approve(){if(posting && await submit(()=>purchaseInvoicePostingApi.post(scope,invoiceId,{version:posting.version,digest:posting.digest}))){setConfirm(false);refresh();}}
  async function withdraw(){if(!invoice||!reason.trim())return withdrawal.reject({reason:'علت ابطال را وارد کنید.'});if(await withdrawal.submit(()=>purchaseInvoicePostingApi.withdraw(scope,invoiceId,{version:invoice.version,reason:reason.trim()})))router.push(`/companies/${id}/purchases/services`);}
  const loading = document.loading || resource.loading || order.loading;
  const error = document.error ?? resource.error ?? order.error;
  const actions = !loading && !error && invoice && invoice.warehouse_id === null && <>
    {posting && invoice.status === 'draft' && can('purchasing', 'approve') && can('journals', 'approve') && can('journals', 'post') &&
      <Button icon={detailIcon('status')} onClick={() => setConfirm(true)}>تأیید نسخه و ثبت قطعی</Button>}
    {invoice.status === 'draft' && can('purchasing', 'approve') && can('journals', 'view') &&
      <Button icon={detailIcon('cancel')} variant="destructive" onClick={() => setWithdrawing(true)}>ابطال پیش‌نویس</Button>}
    {invoice.status === 'posted' && can('settlements', 'view') && can('purchasing', 'view') && can('counterparties', 'view') &&
      <ButtonLink icon={detailIcon('balance')} variant="soft" href={`/companies/${id}/treasury/payables`}>بدهی‌های باز</ButtonLink>}
  </>;
  return <><PageHeader icon={<orderIcons.purchase size={24}/>} title="فاکتور خرید خدمات" actions={actions} />
    {loading ? <SkeletonRows/> : error ? <ErrorState message={errorMessage(error)}
      action={<Button onClick={order.error ? order.reload : refresh}>تلاش مجدد</Button>} /> : invoice && invoice.warehouse_id === null ? <>
      <TradeDocumentDetail document={invoice} order={order.data} scope={scope} listPage={0} label="فاکتور خرید خدمات" sections={[
        { value: 'posting', label: 'ثبت حسابداری', content: posting && <PurchaseInvoicePostingReview posting={posting} scope={scope} listPage={0} services /> },
        { value: "tax", label: "مالیات", content: invoice.status!=='withdrawn'&&can('tax','view')&&can('journals','view')&&<InvoiceVatPanel scope={scope} invoice={invoice} revision={revision}/> },
        { value: "returns", label: "برگشت‌ها", content: invoice.status==='posted'&&can('purchase_returns','view')&&can('journals','view')&&<DocumentReturnsPanel scope={scope} invoice={invoice} onPosted={refresh}/> },
        { value: "settlements", label: "تسویه‌ها", content: invoice.status==='posted'&&order.data&&can('settlements','view')&&can('settlement_adjustments','view')&&<SettlementAdjustmentsPanel invoice={invoice} partyId={order.data.counterparty_id} kind="purchase" onPosted={refresh}/> }
      ]}/>
    </>:<EmptyState title="پیش‌نویس فاکتور خدمات در دسترس نیست."/>}
    <DialogPresence>{confirm&&posting&&<ConfirmDialog open title="ثبت قطعی فاکتور خدمات" description={<PurchaseInvoicePostingReview posting={posting} scope={scope} listPage={0} services/>} confirmLabel="تأیید و ثبت قطعی" error={formError} busy={busy} onCancel={()=>setConfirm(false)} onConfirm={()=>void approve()}/>}</DialogPresence>
    <DialogPresence>{withdrawing&&<Dialog open title="ابطال پیش‌نویس فاکتور خدمات" onClose={()=>setWithdrawing(false)} headerActions={<Button busy={withdrawal.busy} onClick={()=>void withdraw()}>تأیید ابطال</Button>}><TextField id="service-withdraw-reason" label="علت ابطال" required value={reason} onChange={event=>setReason(event.target.value)} error={withdrawal.fieldErrors.reason}/><FormMessage>{withdrawal.formError}</FormMessage></Dialog>}</DialogPresence>
  </>;
}
