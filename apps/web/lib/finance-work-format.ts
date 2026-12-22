import type { FinanceAction, WorkEvidence, WorkKind, WorkStatus } from '@/lib/api/finance-work';
import { formatJournalAmount } from '@/lib/journal-format';

export const workKindLabels: Record<WorkKind, string> = {
  cash_floor: 'کسری حداقل نقدینگی', negative_cash: 'کمبود وجه نقد', inventory_difference: 'مغایرت موجودی',
  bank_difference: 'مغایرت بانکی', journal_draft: 'پیش‌نویس سند حسابداری', close_blocker: 'مانع بستن دوره',
  collection_due: 'مطالبات سررسید‌شده', collection_followup: 'پیگیری وصول', payment_due: 'بدهی سررسید‌شده',
};
export const workStatusLabels: Record<WorkStatus, string> = { open: 'باز', in_progress: 'در حال رسیدگی', resolved: 'رسیدگی‌شده' };
export const workBasisLabels: Record<string, string> = {
  cash_floor: 'کسری حداقل نقدینگی در پیش‌بینی مبنا', negative_cash: 'کسری وجه نقد در پیش‌بینی مبنا',
  stock_less_ledger: 'ارزش موجودی منهای ماندهٔ دفتر کل', bank_statement_unmatched_amount: 'ماندهٔ تطبیق‌نیافتهٔ تراکنش بانکی',
  draft_debits: 'جمع بدهکار پیش‌نویس', close_case: 'پروندهٔ کنترل پایان دوره',
  receipt_invoice_open_balance: 'ماندهٔ باز صورت‌حساب فروش', payment_invoice_open_balance: 'ماندهٔ باز صورت‌حساب خرید',
};
export const automationLabels: Record<FinanceAction['action'], string> = {
  journal_draft: 'پیش‌نویس از روی سند الگو', case_reminder: 'یادآوری رسیدگی', case_assignment: 'ارجاع خودکار کار',
  collection_reminder: 'یادآوری وصول مطالبات', payment_reminder: 'یادآوری پرداخت بدهی',
  journal_approval_routing: 'ارجاع سند برای تأیید', report_delivery: 'تحویل گزارش',
};
export const outcomeLabels: Record<string, string> = {
  approval_routed: 'پروندهٔ تأیید ایجاد شد', draft_created: 'پیش‌نویس ایجاد شد', delivery_queued: 'در صف تحویل گزارش',
  invoice_reminder_created: 'کار پیگیری صورت‌حساب ایجاد شد', invoice_due_date_unknown: 'سررسید صورت‌حساب نامشخص است',
  invoice_not_due: 'سررسید نرسیده است', invoice_balance_cleared: 'ماندهٔ صورت‌حساب تسویه شده است', case_resolved: 'کار قبلاً رسیدگی شده است',
  case_assigned: 'کار ارجاع شد', case_reminder_due: 'موعد یادآوری رسیدگی فرا رسید', impact_condition_unmet: 'شرط مبلغ برقرار نیست',
  approval_amount_condition_unmet: 'شرط مبلغ تأیید برقرار نیست', PermissionDeniedError: 'مجوز لازم در زمان اجرا وجود نداشت',
  NotFoundError: 'منبع یا عضو در دسترس نبود', InvalidInputError: 'اطلاعات یا شرایط اجرای قاعده معتبر نبود',
  ConflictError: 'نسخه یا وضعیت منبع تغییر کرده بود',
};
export const workAmount = (value: string | null) => value === null ? 'نامشخص' : `\u2066${formatJournalAmount(value, 'IRR')}\u2069 ریال`;

export function evidenceHref(company: string, evidence: WorkEvidence) {
  const base = `/companies/${company}`;
  const source = evidence.source;
  const path = evidence.source_path;
  const prefix = `/api/companies/${company}/`;
  if (!path.startsWith(prefix)) return null;
  switch (source.kind) {
    case 'journal_draft': {
      const match = /\/versions\/(\d+)$/.exec(path);
      return `${base}/journals/${source.source_id}${match ? `?version=${match[1]}` : ''}`;
    }
    case 'bank_difference': return `${base}/reconciliation?line=${source.source_id}`;
    case 'cash_floor':
    case 'negative_cash': return `${base}/treasury/liquidity/forecast?as_of=${source.as_of}`;
    case 'inventory_difference': return `${base}/reconciliation/inventory?through=${source.as_of}`;
    case 'close_blocker': return `${base}/settings/periods${evidence.fiscal_year ? `/${evidence.fiscal_year}` : ''}`;
    case 'collection_due':
    case 'collection_followup':
    case 'payment_due': {
      const query = new URLSearchParams(path.split('?')[1] ?? '');
      if (source.source_id) query.set('invoice', source.source_id);
      return `${base}/treasury/${source.kind === 'payment_due' ? 'payables' : 'receivables'}?${query}`;
    }
  }
}
