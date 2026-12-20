'use client';

import { useState } from 'react';
import { Button,ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { tradeApprovalApi } from '@/lib/api/trade-approval';
import type { Order } from '@/lib/api/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, tradeOrderKind } from '@/lib/trade-orders';

export function OrderApprovalPanel({ order, onApproved }: { order: Order; onApproved: () => void }) {
  const { company: { company_id: id }, can, access } = useCompany();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [warehouse, setWarehouse] = useState('');
  const [date, setDate] = useState(() => journalDateInput(order.order_date));
  const [reason, setReason] = useState('');
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('order-approval');
  const purchase = order.kind === 'purchase';
  const orderModule = tradeOrderKind[order.kind].module;
  const purchaseReview = useResource(purchase ? `purchase-review:${id}:${order.id}:${order.version}` : null,
    (signal) => tradeApprovalApi.purchase(id, order.id, signal));
  const saleReview = useResource(!purchase ? `sale-review:${id}:${order.id}:${order.version}` : null,
    (signal) => tradeApprovalApi.sale(id, order.id, signal));
  const review = purchase ? purchaseReview : saleReview;
  const warehouses = useResource(open && purchase && can('warehouses', 'view') ? `approval-warehouses:${id}` : null,
    (signal) => masterApi.list(id, 'warehouse', signal));
  const credit = useResource(open && !purchase ? `credit:${id}:${order.counterparty_id}:${order.order_date}` : null,
    (signal) => tradeApprovalApi.credit(id, order.counterparty_id, order.order_date, signal));
  const assessment = purchaseReview.data;
  const overruns = assessment?.budget_assessments.filter((entry) => entry.exceeds_limit) ?? [];
  const requiresException = overruns.length > 0;
  const blockedByBudget = overruns.some(entry=>entry.overrun_policy==='block');
  const exceptionPermitted = can('budgets','approve') && (!overruns.some(entry=>entry.project_id||entry.cost_center_id)||can('dimensions','view'));
  const cannotApproveBudget = purchase && requiresException && (blockedByBudget||!exceptionPermitted);

  const canApprove = can(orderModule, 'approve') && (!purchase || can('warehouses', 'view'));
  const eligibleWarehouses = (warehouses.data ?? []).filter((entry) => entry.is_active &&
    (!order.branch_id || !entry.branch_id || entry.branch_id === order.branch_id));

  async function approve() {
    const current = review.data;
    if (!current || current.version !== order.version) return;
    if (purchase) {
      const expected = journalDateToIso(date);
      if (cannotApproveBudget) return;
      if (!warehouse || !expected || (requiresException && !reason.trim())) {
        return reject({
          ...(!warehouse ? { warehouse_id: 'انبار را انتخاب کنید.' } : {}),
          ...(!expected ? { expected_receipt_date: 'تاریخ معتبر وارد کنید.' } : {}),
          ...(requiresException && !reason.trim() ? { exception_reason: 'دلیل استثنا را وارد کنید.' } : {}),
        });
      }
      const result = await submit(() => tradeApprovalApi.approvePurchase(id, order.id, {
        version: current.version, digest: current.digest, warehouse_id: warehouse,
        expected_receipt_date: expected, exception_reason: requiresException ? reason.trim() : null,
        exception_budget_digest: requiresException ? assessment?.exception_budget_digest ?? null : null,
      }));
      if (!result) return;
      purchaseReview.setData(result);
    } else {
      const result = await submit(() => tradeApprovalApi.approveSale(id, order.id, {
        version: current.version, digest: current.digest, exception_reason: reason.trim() || null,
      }));
      if (!result) return;
      saleReview.setData(result);
    }
    toast.success('سفارش تأیید شد.');
    setOpen(false);
    onApproved();
  }

  return <Panel className="flex flex-col gap-3" aria-label="تأیید سفارش">
    <PanelTitle>تأیید سفارش</PanelTitle>
    {review.loading ? <SkeletonRows rows={2} /> : review.error ? <ErrorState message={errorMessage(review.error)} /> : review.data ? <>
      {purchase && assessment ? <>
        {assessment.approval ? <p className="text-sm">تاریخ مورد انتظار دریافت: {formatDate(assessment.approval.expected_receipt_date)}</p> : null}
        <p className="text-sm">تعهد باقی‌مانده: {formatOrderAmount(assessment.remaining_value_irr)}</p>
        {assessment.budget_decisions?.length>0&&<div className="grid gap-2"><h3 className="text-sm font-medium">بودجه تأیید‌شده هنگام ایجاد تعهد</h3>{assessment.budget_decisions.map(entry=><div key={entry.budget_id} className="rounded-control bg-canvas p-3 text-sm"><p>نسخه {toPersianDigits(String(entry.budget_version))} · تعهد سفارش {formatOrderAmount(entry.order_commitment_irr)}</p><p>مانده پس از سفارش {formatOrderAmount(entry.available_after_irr)}</p>{entry.exception_reason&&<p className="text-warning">علت استثنا {entry.exception_reason}</p>}</div>)}</div>}
        {can('budgets','view')&&<ButtonLink className="self-start" variant="ghost" href={`/companies/${id}/budgets`}>بودجه و تعهدات خرید</ButtonLink>}
        <dl className="grid gap-2 sm:grid-cols-2">{assessment.lines.map((line) => <div key={line.order_line_id} className="rounded-control bg-canvas p-3">
          <dt className="font-medium">{order.lines.find((item) => item.id === line.order_line_id)?.item_name ?? line.item_id}</dt>
          <dd className="text-sm">دریافت‌شده {formatOrderQuantity(line.received_quantity)} · باقی‌مانده {formatOrderQuantity(line.remaining_quantity)}</dd>
        </div>)}</dl>
      </> : saleReview.data?.approved_at ? <p className="text-sm">سفارش فروش تأیید شده است.</p> : null}
      {order.status === 'draft' && canApprove ? <Button className="self-end" onClick={() => { clearErrors(); setReason(''); setOpen(true); }}>بازبینی و تأیید سفارش</Button> : null}
    </> : null}
    <Dialog open={open} onClose={() => { if (!busy) setOpen(false); }} title="تأیید نسخهٔ سفارش"
      footer={<><Button variant="secondary" disabled={busy} onClick={() => setOpen(false)} data-initial-focus>انصراف</Button>
        <Button busy={busy} busyLabel="در حال تأیید" disabled={!review.data || cannotApproveBudget || (purchase && (warehouses.loading || (requiresException && !assessment?.exception_budget_digest)))} onClick={() => void approve()}>تأیید سفارش</Button></>}>
      <div className="flex flex-col gap-4">
        <p>نسخهٔ {toPersianDigits(String(order.version))} · {order.counterparty_name} · {formatOrderAmount(order.subtotal_irr)}</p>
        {purchase ? <>
          <SelectField id="order-approval-warehouse_id" label="انبار دریافت" required value={warehouse}
            options={eligibleWarehouses.map((entry) => ({ value: entry.id, label: entry.name }))}
            placeholder="انتخاب انبار" onChange={(event) => setWarehouse(event.target.value)} error={fieldErrors.warehouse_id} />
          <TextField id="order-approval-expected_receipt_date" label="تاریخ مورد انتظار دریافت (شمسی)" calendar required
            value={date} onChange={(event) => setDate(event.target.value)} error={fieldErrors.expected_receipt_date} />
          {assessment?.budget_assessments.map(entry=><div key={entry.budget_id} className="rounded-control bg-canvas p-3 grid gap-1 text-sm"><p className="font-medium">بودجه {entry.project_id&&entry.cost_center_id?'پروژه و مرکز هزینه':entry.project_id?'پروژه':entry.cost_center_id?'مرکز هزینه':'شعبه'} · نسخه {toPersianDigits(String(entry.budget_version))}</p><p>عملکرد {formatOrderAmount(entry.actual_irr)} · تعهد باز {formatOrderAmount(entry.committed_irr)}</p><p>تعهد این سفارش {formatOrderAmount(entry.order_commitment_irr)}</p><p className={entry.exceeds_limit?'text-warning':''}>مانده پس از سفارش {formatOrderAmount(entry.available_after_irr)} · {entry.overrun_policy==='block'?'مسدودسازی مازاد':'استثنای مجاز'}</p></div>)}
          {blockedByBudget&&<FormMessage tone="warning">این سفارش از سقف بودجه دارای سیاست مسدودسازی بیشتر است.</FormMessage>}
          {!blockedByBudget&&requiresException&&!exceptionPermitted&&<FormMessage tone="warning">برای تأیید مازاد، مجوز تأیید بودجه لازم است.</FormMessage>}
          {warehouses.error ? <FormMessage>{errorMessage(warehouses.error)}</FormMessage> : null}
        </> : credit.loading ? <SkeletonRows rows={2} /> : credit.error ? <ErrorState message={errorMessage(credit.error)} /> : credit.data ? <div className="space-y-2 text-sm">
          <p>مطالبات باز: {formatOrderAmount(credit.data.open_receivables_irr)}</p>
          <p>تحویل بدون فاکتور: {formatOrderAmount(credit.data.unbilled_deliveries_irr)}</p>
          <p>تعهد سفارش‌ها: {formatOrderAmount(credit.data.order_commitments_irr)}</p>
          <p>سقف اعتبار{credit.data.credit_group?` گروه ${credit.data.credit_group}`:''}: {credit.data.limit_irr === null ? 'تعریف نشده' : formatOrderAmount(credit.data.limit_irr)}</p>
          <p>اعتبار قابل استفاده: {credit.data.available_credit_irr === null ? 'نامشخص' : formatOrderAmount(credit.data.available_credit_irr)}</p>
          {credit.data.coverage === 'visible_branches' ? <p className="text-warning">پوشش محدود به شعب قابل دسترسی است.</p> : null}
        </div> : null}
        {(purchase && requiresException && !cannotApproveBudget) || (!purchase && access?.branch_scope === 'all') ?
          <TextField id="order-approval-exception_reason" label={purchase ? 'دلیل استثنای بودجه' : 'دلیل استثنای سقف اعتبار (در صورت نیاز)'} required={purchase}
            value={reason} onChange={(event) => setReason(event.target.value)} error={fieldErrors.exception_reason} maxLength={500} /> : null}
        <FormMessage>{formError}</FormMessage>
      </div>
    </Dialog>
  </Panel>;
}
