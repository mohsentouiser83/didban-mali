'use client';
import { detailIcon } from '@/components/ui/detail';

import { FxRateFields } from './fx-rate-fields';
import type { FxRate } from '@/lib/api/fx-rates';
import { useState } from 'react';
import { usePathname, useSearchParams } from 'next/navigation';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { LinkedCostJournalReviews } from './linked-cost-journal-reviews';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { DetailField, FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { chartApi } from '@/lib/api/chart';
import { masterApi } from '@/lib/api/master-data';
import { AmountField } from '@/components/ui/amount-field';
import { journalsApi } from '@/lib/api/journals';
import type { TradeDocument, TradeDocumentScope } from '@/lib/api/trade-documents';
import { tradeReturnsApi, type ReturnRecord } from '@/lib/api/trade-returns';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';
import { returnModule } from '@/lib/trade-navigation';

export function DocumentReturnsPanel({ scope, invoice, onPosted }: { scope: TradeDocumentScope; invoice: TradeDocument; onPosted: () => void }) {
  const { can } = useCompany();
  const { companyId: id, kind } = scope;
  const orderModule = returnModule(kind);
  const services = kind==='purchase' && invoice.warehouse_id===null;
  const allowed = can(orderModule,'view') && (services||can('inventory','view')) && can('journals','view');
  const resource = useResource(allowed && invoice.status === 'posted' ? `returns:${id}:${kind}:${invoice.id}` : null, (signal) => tradeReturnsApi.list(id,kind,invoice.id,signal));
  const params=useSearchParams(),router=useRouter(),pathname=usePathname();
  const [creating, setCreating] = useState(params.get('new_return') === '1');
  const [localSelected, setSelected] = useState<ReturnRecord | null>(null);
  const requested=params.get('return_id');
  const [dismissed,setDismissed]=useState<string|null>(null);
  const selected=localSelected??(requested&&requested!==dismissed?resource.data?.find(row=>row.id===requested):null);
  function closeReview(){
    setSelected(null);setDismissed(requested);
    if(requested){const next=new URLSearchParams(params);next.delete('return_id');router.replace(next.size?`${pathname}?${next}`:pathname,{scroll:false});}
  }
  if (!allowed || invoice.status !== 'posted') return null;
  const canCreate = can(orderModule,'create') && (services||can('inventory','create'))
    && invoice.lines.some(line => !line.asset_category_id && (services || line.matches.length > 0))
    && (kind !== 'purchase' || services || !invoice.currency_code || invoice.currency_code === 'IRR');
  function closeForm() {
    setCreating(false);
    if (params.has('new_return')) {
      const next = new URLSearchParams(params);
      next.delete('new_return');
      router.replace(next.size ? `${pathname}?${next}` : pathname, { scroll: false });
    }
  }
  const update = (item: ReturnRecord) => { setSelected(item); resource.reload(); if (item.status === 'posted') onPosted(); };

  return <Panel className="flex flex-col gap-3" aria-label="برگشت‌ها">
    <div className="flex flex-wrap justify-between gap-2"><PanelTitle>برگشت‌ها</PanelTitle>
      {canCreate ? <Button icon={detailIcon('transfer')} variant="soft" onClick={() => setCreating(true)}>ثبت برگشت</Button> : null}</div>
    {resource.loading ? <SkeletonRows /> : resource.error ? <ErrorState message={errorMessage(resource.error)} /> : <Table stickyFirstColumn caption="برگشت‌های فاکتور" emptyContent={<EmptyState title="برگشتی ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>تاریخ</TH><TH>مقدار</TH><TH>وضعیت</TH></tr></THead><tbody>{resource.data?.length ? resource.data.map((item) => <TR key={item.id} detail={() => setSelected(item)}>
        <TD><TableDataButton onClick={() => setSelected(item)}>{item.reference}</TableDataButton></TD><TD>{formatDate(item.document_date)}</TD><TD>{formatOrderQuantity(item.quantity)}</TD><TD><Badge tone={item.status === 'posted' ? 'success' : 'neutral'}>{item.status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'}</Badge></TD>
      </TR>) : null}</tbody></Table>}
    {requested&&requested!==dismissed&&!resource.loading&&!resource.error&&resource.data&&!resource.data.some(row=>row.id===requested)?<FormMessage>برگشت درخواستی در این فاکتور یافت نشد.</FormMessage>:null}
    <DialogPresence>{creating && canCreate ? <ReturnForm scope={scope} invoice={invoice} onClose={closeForm} onCreated={(item) => { closeForm(); update(item); }} /> : null}</DialogPresence>
    <DialogPresence>{selected ? <ReturnReview scope={scope} services={services} currency={invoice.currency_code??null} record={selected} onClose={closeReview} onUpdated={update} /> : null}</DialogPresence>
  </Panel>;
}

function ReturnForm({ scope, invoice, onClose, onCreated }: { scope: TradeDocumentScope; invoice: TradeDocument; onClose: () => void; onCreated: (item: ReturnRecord) => void }) {
  const [lineId, setLineId] = useState('');
  const [match, setMatch] = useState('');
  const [date, setDate] = useState(journalDateInput);
  const [quantity, setQuantity] = useState('');
  const [reference, setReference] = useState('');
  const [evidence, setEvidence] = useState('');
  const [state, setState] = useState<'available' | 'quarantined'>('available');
  const requestKey = useTradeDraftRequestKey();
  const { busy, fieldErrors, formError, submit, reject, clearFieldErrors } = useFormSubmit('return', {
    receipt_line_id: 'source', dispatch_line_id: 'source',
    inspection_evidence: 'evidence', return_evidence: 'evidence',
  });
  const services = scope.kind === 'purchase' && invoice.warehouse_id === null;
  const lines = invoice.lines.filter(item => !item.asset_category_id && (services || item.matches.length));
  const line = lines.find(item => item.id === lineId);

  function changeLine(id: string) {
    setLineId(id);
    setMatch('');
    clearFieldErrors(['invoice_line_id', 'source', 'quantity']);
  }

  async function save() {
    const iso = journalDateToIso(date);
    const qty = parseOrderDecimal(quantity);
    const errors: Record<string, string> = {};
    if (!line) errors.invoice_line_id = 'ردیف فاکتور را انتخاب کنید.';
    if (!services && !match) errors.source = 'ردیف گردش را انتخاب کنید.';
    if (!iso) errors.document_date = 'تاریخ معتبر وارد کنید.';
    if (!qty || qty === '0') errors.quantity = 'مقدار مثبت وارد کنید.';
    if (!reference.trim()) errors.reference = 'مرجع را وارد کنید.';
    if (!evidence.trim()) errors.evidence = 'شواهد برگشت را وارد کنید.';
    if (!line || !iso || !qty || Object.keys(errors).length) return reject(errors);
    const body = {
      invoice_id: invoice.id, invoice_line_id: line.id, document_date: iso,
      quantity: qty, reference: reference.trim(),
      ...(scope.kind === 'purchase'
        ? { receipt_line_id: services ? null : match, return_evidence: evidence.trim() }
        : { dispatch_line_id: match, stock_state: state, inspection_evidence: evidence.trim() }),
    };
    const result = await submit(() => tradeReturnsApi.create(scope.companyId, scope.kind, body, requestKey(body)));
    if (result) onCreated(result);
  }
  return <Dialog open placement="end" title="پیش‌نویس برگشت" onClose={() => { if (!busy) onClose(); }} headerActions={<Button busy={busy} onClick={() => void save()}>ایجاد برگشت</Button>}>
    <div className="flex flex-col gap-3">
      <SelectField id="return-invoice_line_id" label="ردیف فاکتور" required value={lineId} placeholder="انتخاب"
        options={lines.map(item => ({ value: item.id, label: `${item.item_name} · ${toPersianDigits(String(item.position))}` }))}
        onChange={event => changeLine(event.target.value)} error={fieldErrors.invoice_line_id} disabled={busy} />
      {!services && <SelectField id="return-source" label={scope.kind === 'purchase' ? 'ردیف رسید تطبیق‌یافته' : 'ردیف حواله تطبیق‌یافته'}
        required value={match} placeholder="انتخاب" disabled={busy}
        options={(line?.matches ?? []).map(item => ({ value: item.document_line_id,
          label: `${item.document_id.slice(0, 8)} · ${formatOrderQuantity(item.quantity)}` }))}
        onChange={event => { setMatch(event.target.value); clearFieldErrors(['source', 'quantity']); }} error={fieldErrors.source} />}
      <TextField id="return-document_date" label="تاریخ شمسی" calendar required value={date} disabled={busy}
        onChange={event => { setDate(event.target.value); clearFieldErrors(['document_date']); }} error={fieldErrors.document_date} />
      <TextField id="return-quantity" label="مقدار برگشت" required value={quantity} disabled={busy}
        onChange={event => { setQuantity(event.target.value); clearFieldErrors(['quantity']); }} error={fieldErrors.quantity} />
      {scope.kind === 'sale' && <SelectField id="return-stock_state" label="وضعیت کالا" value={state} disabled={busy}
        options={[{ value: 'available', label: 'قابل فروش' }, { value: 'quarantined', label: 'قرنطینه' }]}
        onChange={event => setState(event.target.value as typeof state)} />}
      <TextField id="return-reference" label="مرجع" required value={reference} disabled={busy} maxLength={120}
        onChange={event => { setReference(event.target.value); clearFieldErrors(['reference']); }} error={fieldErrors.reference} />
      <TextField id="return-evidence" label="مدرک برگشت" required value={evidence} disabled={busy} maxLength={500}
        onChange={event => { setEvidence(event.target.value); clearFieldErrors(['evidence']); }} error={fieldErrors.evidence} />
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}

function ReturnReview({scope,record,onClose,onUpdated,services,currency}: {currency:string|null;scope: TradeDocumentScope; services:boolean; record: ReturnRecord; onClose: () => void; onUpdated: (item: ReturnRecord) => void}) {
  const { can } = useCompany();
  const orderModule = returnModule(scope.kind);
  const [excessAccount,setExcessAccount]=useState('');
  const [reviewDirty,setReviewDirty]=useState(false);
  const [landed,setLanded]=useState(false);
  const [linked,setLinked]=useState(false);
  const { busy, formError, fieldErrors, submit } = useFormSubmit('return-review', linked?{}:{linked_evidence:'linked'});
  const [linkedFreight,setLinkedFreight]=useState('0'), [linkedClaim,setLinkedClaim]=useState('0');
  const [differenceAccount,setDifferenceAccount]=useState(''), [linkedVat,setLinkedVat]=useState(''), [linkedEvidence,setLinkedEvidence]=useState('');
  const [landedExpense,setLandedExpense]=useState(''), [landedClaim,setLandedClaim]=useState('');
  const [landedParty,setLandedParty]=useState(''), [landedAmount,setLandedAmount]=useState('0'), [landedEvidence,setLandedEvidence]=useState('');
  const parties=useResource((landed||linked)&&can('counterparties','view')?`return-landed-parties:${scope.companyId}`:null,(signal)=>masterApi.list(scope.companyId,'counterparty',signal));
  const [creditRate,setCreditRate]=useState<FxRate|null>(null);
  const accountField=scope.kind==='purchase'?'supplier_claim_account_id':'customer_credit_account_id';
  const accounts=useResource(can('chart_of_accounts','view')?`return-accounts:${scope.companyId}`:null,(signal)=>chartApi.accounts(scope.companyId,{signal}));
  const candidates=(accounts.data??[]).filter((row)=>row.is_active&&row.level==='subsidiary'&&row.normal_balance===(scope.kind==='purchase'?'debit':'credit')&&row.code.startsWith(scope.kind==='purchase'?'1':'3')&&[row.detail1?.type,row.detail2?.type].includes('counterparty')); 
  const expenses=(accounts.data??[]).filter(row=>row.is_active&&row.level==='subsidiary'&&row.normal_balance==='debit'&&/^[78]/.test(row.code)&&!row.detail1?.required&&!row.detail2?.required);
  const journal = useResource(record.journal_id ? `return-journal:${scope.companyId}:${record.journal_id}:${record.version}:${record.status}` : null, (signal) => journalsApi.get(scope.companyId,record.journal_id!,signal));
  const review = journal.data;
  const canPost = can(orderModule,'approve') && (services||can('inventory','approve')) && can('journals','approve') && can('journals','post');
  const canPrepare = record.status !== 'posted' && can(orderModule,'create') && (services||can('inventory','create'));
  async function prepare() {
    const result = await submit(() => tradeReturnsApi.prepare(
      scope.companyId, scope.kind, record, excessAccount || null,
      landed || linked ? {
        landed_expense_account_id: landedExpense || null,
        landed_claim_account_id: landedClaim || null,
        landed_claim_counterparty_id: landedParty || null,
        landed_claim_irr: landed ? landedAmount || '0' : '0',
        landed_evidence: landed ? landedEvidence : '',
        ...(linked ? {
          linked_freight_irr: linkedFreight || '0',
          linked_claim_irr: linkedClaim || '0',
          price_difference_account_id: differenceAccount || null,
          linked_vat_reallocation_irr: linkedVat.trim() || null,
          linked_evidence: linkedEvidence,
        } : {}),
      } : undefined,
      creditRate ? {
        credit_rate_date: creditRate.effective_date,
        credit_rate_version: creditRate.version,
        credit_rate_irr: creditRate.rate_irr,
        credit_rate_source: creditRate.source,
      } : undefined,
    ));
    if (result) {
      setReviewDirty(false);
      onUpdated(result);
    }
  }

  return <Dialog open placement="end" title={record.number ? `${record.reference} · ${record.number}` : record.reference} onClose={() => { if (!busy) onClose(); }}
    headerActions={canPrepare && <Button variant="soft" icon={detailIcon('edit')} busy={busy}
      onClick={() => void prepare()}>آماده‌سازی سند</Button>}>
    <div className="flex flex-col gap-3">
      <p>مقدار برگشت: {formatOrderQuantity(record.quantity)} · {formatDate(record.document_date)}</p>
      {canPrepare ? <>
        {accounts.loading?<SkeletonRows rows={1}/>:accounts.error?<ErrorState message={errorMessage(accounts.error)}/>:can('chart_of_accounts','view')?<SelectField id={`return-review-${accountField}`} label={scope.kind==='purchase'?'حساب مطالبه از تأمین‌کننده (در صورت مازاد برگشت)':'حساب اعتبار مشتری (در صورت مازاد برگشت)'} value={excessAccount} options={[{value:'',label:'انتخاب حساب در صورت نیاز'},...candidates.map((row)=>({value:row.id,label:`${row.code} · ${row.title}`}))]} onChange={(e)=>{setExcessAccount(e.target.value);setReviewDirty(true);}} error={fieldErrors[accountField]}/>:null}
        {services&&currency&&currency!=="IRR"?<FxRateFields prefix="return-review" fixedCurrency optionalRate rateField="credit_rate_version" rateLabel="نرخ مطالبه مازاد (در صورت نیاز)" rateError={fieldErrors.credit_rate_version} currency={currency} rate={creditRate} setCurrency={()=>{}} setRate={value=>{setCreditRate(value);setReviewDirty(true);}} date={record.document_date}/>:null}
        {scope.kind==='purchase'&&!services?<>
          <CheckboxField id="return-review-landed" label="کالای برگشتی دارای هزینه جانبی سرمایه‌ای است" checked={landed} onChange={event=>{setLanded(event.target.checked);setReviewDirty(true);}}/>
          <CheckboxField id="return-review-linked" label="بهای خرید قبلاً اصلاح شده است" aria-invalid={Boolean(fieldErrors.linked)} aria-describedby={fieldErrors.linked?"return-review-linked-error":undefined} checked={linked} onChange={event=>{setLinked(event.target.checked);setReviewDirty(true);}}/>
          {fieldErrors.linked&&!linked?<div id="return-review-linked-error"><FormMessage>{fieldErrors.linked}</FormMessage></div>:null}
          {landed||linked?<div className="space-y-3 rounded-control border border-border p-3">
            <SelectField id="return-review-landed_expense_account_id" label="حساب هزینه بخش غیرقابل بازیافت" value={landedExpense} options={[{value:'',label:'انتخاب در صورت نیاز'},...expenses.map(row=>({value:row.id,label:`${row.code} · ${row.title}`}))]} onChange={event=>{setLandedExpense(event.target.value);setReviewDirty(true);}} error={fieldErrors.landed_expense_account_id}/>
            {landed?<AmountField id="return-review-landed_claim_irr" label="مبلغ قابل مطالبه هزینه جانبی (ریال)" value={landedAmount} onValueChange={value=>{setLandedAmount(value);setReviewDirty(true);}} error={fieldErrors.landed_claim_irr}/>:null}
            {(landed&&landedAmount&&landedAmount!=='0')||(linked&&linkedClaim&&linkedClaim!=='0')?<>
              <SelectField id="return-review-landed_claim_account_id" label="حساب مطالبه هزینه جانبی" required value={landedClaim} options={[{value:'',label:'انتخاب حساب'},...candidates.filter(row=>row.code.startsWith("104")).map(row=>({value:row.id,label:`${row.code} · ${row.title}`}))]} onChange={event=>{setLandedClaim(event.target.value);setReviewDirty(true);}} error={fieldErrors.landed_claim_account_id}/>
              <SelectField id="return-review-landed_claim_counterparty_id" label="تأمین‌کننده یا حمل‌کننده متعهد" required value={landedParty} options={[{value:'',label:'انتخاب طرف حساب'},...(parties.data??[]).filter(row=>row.is_active).map(row=>({value:row.id,label:row.name}))]} onChange={event=>{setLandedParty(event.target.value);setReviewDirty(true);}} error={fieldErrors.landed_claim_counterparty_id}/>
            </>:null}
            {landed?<TextField id="return-review-landed_evidence" label="مدرک بازیافت یا عدم بازیافت هزینه جانبی" required maxLength={500} value={landedEvidence} onChange={event=>{setLandedEvidence(event.target.value);setReviewDirty(true);}} error={fieldErrors.landed_evidence}/>:null}
            {linked?<div className="space-y-3">
              <AmountField id="return-review-linked_freight_irr" label="سهم هزینه جانبی اصلاح‌شده (ریال)" value={linkedFreight} onValueChange={value=>{setLinkedFreight(value);setReviewDirty(true);}} error={fieldErrors.linked_freight_irr}/>
              <AmountField id="return-review-linked_claim_irr" label="سهم قابل مطالبه (ریال)" value={linkedClaim} onValueChange={value=>{setLinkedClaim(value);setReviewDirty(true);}} error={fieldErrors.linked_claim_irr}/>
              <SelectField id="return-review-price_difference_account_id" label="حساب اختلاف بهای برگشت" value={differenceAccount} options={[{value:'',label:'انتخاب در صورت نیاز'},...(accounts.data??[]).filter(row=>row.is_active&&row.level==='subsidiary'&&/^[678]/.test(row.code)&&!row.detail1?.required&&!row.detail2?.required).map(row=>({value:row.id,label:row.code+' · '+row.title}))]} onChange={event=>{setDifferenceAccount(event.target.value);setReviewDirty(true);}} error={fieldErrors.price_difference_account_id}/>
              <TextField id="return-review-linked_vat_reallocation_irr" label="اختلاف مالیات سرمایه‌ای (ریال، با علامت)" value={linkedVat} onChange={event=>{setLinkedVat(event.target.value);setReviewDirty(true);}} error={fieldErrors.linked_vat_reallocation_irr}/>
              <TextField id="return-review-linked_evidence" label="مدرک اصلاح بها و مطالبه" required maxLength={500} value={linkedEvidence} onChange={event=>{setLinkedEvidence(event.target.value);setReviewDirty(true);}} error={fieldErrors.linked_evidence}/>
            </div>:null}
          </div>:fieldErrors.landed_evidence?<FormMessage>{fieldErrors.landed_evidence}</FormMessage>:null}
        </>:null}
      </> : null}
      {review ? <>
        {record.original_amount&&<p>مبلغ برگشت {formatOrderQuantity(record.original_amount)} <bdi>{record.currency_code}</bdi> · طلب ارزی {formatOrderQuantity(record.credit_original_amount??"0")} <bdi>{record.currency_code}</bdi>{record.credit_rate_irr?<> · نرخ طلب {formatOrderQuantity(record.credit_rate_irr)} ریال · {record.credit_rate_source} · نسخه {record.credit_rate_version}</>:null}</p>}
        {record.vat_original_amount!=null?<p>مالیات برگشت {formatOrderQuantity(record.vat_original_amount)} <bdi>{record.currency_code}</bdi></p>:null}
        <p>نسخهٔ {toPersianDigits(String(review.version))} · جمع {formatOrderAmount(review.total_debit_irr)}</p>
        <dl className="grid gap-2 sm:grid-cols-2">{[
          ['اصلاح مالیات ارزش افزوده',record.vat_irr], ['مالیات غیرقابل بازیافت برگشتی',record.nonrecoverable_vat_irr], ['اختلاف تسعیر',record.exchange_difference_irr], ['کاهش بدهی', record.payable_reduction_irr], ['مطالبه از تأمین‌کننده', record.supplier_claim_irr],
          ['کاهش مطالبات', record.receivable_reduction_irr], ['اعتبار مشتری', record.customer_credit_irr],
          ['بهای خروج موجودی', record.inventory_cost_irr], ['بهای برگشت خدمت', record.service_cost_irr], ['هزینه جانبی غیرقابل بازیافت', record.landed_expense_irr], ['طلب هزینه جانبی', record.landed_claim_irr], ['بهای بازیابی‌شده', record.restored_cost_irr], ['هزینه جانبی اصلاح‌شده', record.linked_freight_expense_irr], ['مطالبه هزینه جانبی اصلاح‌شده', record.linked_freight_claim_irr], ['اختلاف بهای برگشت', record.price_difference_irr],
        ].filter((entry) => entry[1] !== undefined && entry[1] !== null).map(([label, amount]) => <DetailField key={label} label={label!} icon={detailIcon('amount')}>{formatOrderAmount(amount!)}</DetailField>)}</dl>
        <Table caption="ردیف‌های برگشت"><THead><tr><TH>حساب</TH><TH>طرف</TH><TH>مبلغ</TH></tr></THead><tbody>{review.lines.map((line,i) => <TR key={i}><TD>{line.account_title}</TD><TD>{line.side === 'debit' ? 'بدهکار' : 'بستانکار'}</TD><TD>{formatOrderAmount(line.amount_irr)}</TD></TR>)}</tbody></Table>
        {record.linked_cost_journals?.length?<LinkedCostJournalReviews rows={record.linked_cost_journals}/>:null}
        <ButtonLink icon={detailIcon('evidence')} variant="soft" href={`/companies/${scope.companyId}/journals/${review.id}`}>مشاهدهٔ سند</ButtonLink>
        {record.status !== 'posted' && canPost && !reviewDirty && record.digest === review.digest && record.version === review.version ? <Button busy={busy} onClick={async () => { const result = await submit(() => tradeReturnsApi.post(scope.companyId,scope.kind,record)); if (result) onUpdated(result); }}>تأیید نسخه و ثبت قطعی برگشت</Button> : null}
      </> : journal.loading ? <SkeletonRows /> : null}
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
