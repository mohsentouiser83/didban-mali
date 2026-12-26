import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { ChecklistIcon as ListChecksIcon } from '@solar-icons/react/linear/checklist';
import { DangerTriangleIcon as WarningIcon } from '@solar-icons/react/line-duotone/danger-triangle';
import { DangerCircleIcon as WarningCircleIcon } from '@solar-icons/react/line-duotone/danger-circle';
import { liquidityLabel } from '@/components/treasury/liquidity-shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import type { CloseCheck, CloseControl, EvidenceCategory } from '@/lib/api/fiscal-close';
import { toPersianDigits } from '@/lib/format';
import { formatJournalAmount } from '@/lib/journal-format';

export const digits = (value: number) => toPersianDigits(String(value));
export const money = (value: string | null) => value === null ? 'نامشخص' : `${formatJournalAmount(value, 'IRR')} ریال`;
export const controlLabels: Record<CloseControl, string> = {
  inventory: 'موجودی کالا', receivables: 'حساب‌های دریافتنی', payables: 'حساب‌های پرداختنی', bank: 'بانک', cash: 'صندوق', checks: 'چک‌ها', notes_receivable: 'اسناد دریافتنی', notes_in_collection: 'اسناد در جریان وصول', notes_payable: 'اسناد پرداختنی', payroll: 'حقوق و دستمزد', fixed_assets: 'دارایی‌های ثابت', tax: 'مالیات', goods_received_not_invoiced: 'کالای دریافت‌شده بدون فاکتور', unbilled_sales: 'فروش بدون فاکتور', cash_in_transit: 'وجوه در راه', pending_corrections: 'اصلاحات در انتظار',
};
const states = { matched: 'تطبیق‌شده', differences: 'دارای اختلاف', no_activity: 'فاقد گردش', attention: 'نیازمند بررسی', incomplete: 'پوشش ناقص' };
const limits: Record<string, string> = { permission_scope: 'محدودیت دسترسی', missing_control_account: 'حساب کنترل تعریف نشده', vat_only: 'محدود به ارزش افزوده', statutory_filing_evidence: 'شواهد ارسال قانونی', statutory_remittances: 'پرداخت‌های قانونی', unclassified_cash_flows: 'جریان‌های نقد طبقه‌بندی‌نشده', approved_comparative_package_unavailable: 'بسته مقایسه‌ای تأیید‌شده در دسترس نیست', managed_reconciliation_evidence_unavailable: 'شواهد اختتامیه سیستمی در دسترس نیست', opening_journal_unavailable: 'سند افتتاحیه در دسترس نیست', no_statutory_statement_disclosures: 'افشا‌های صورت‌های مالی قانونی در دسترس نیست' };
export const coverageLabel = (key: string) => limits[key] ?? liquidityLabel(key);
export const categoryLabels: Record<EvidenceCategory, string> = { opening: 'افتتاحیه', closing: 'اختتامیه', adjustment: 'تعدیلات', activity: 'گردش عملیاتی' };
export function CheckBadge({ check }: { check: CloseCheck }) {
  return <Badge tone={check.status === 'matched' ? 'success' : check.status === 'no_activity' ? 'neutral' : 'warning'}>{states[check.status]}</Badge>;
}
export function CloseChecksTable({ checks, actions }: { checks: CloseCheck[]; actions?: (check: CloseCheck) => React.ReactNode }) {
  return <Table stickyFirstColumn caption="کنترل‌های پایان دوره"
    statistics={{ metrics: [
      { label: 'تعداد کنترل‌ها', kind: 'count', icon: ListChecksIcon },
      { label: 'تطبیق‌شده', kind: 'count', icon: CheckCircleIcon, group: 'matched' },
      { label: 'دارای اختلاف', kind: 'count', icon: WarningCircleIcon, group: 'differences' },
      { label: 'پوشش ناقص', kind: 'count', icon: WarningIcon, group: 'incomplete' },
    ] }} className="[&_table]:min-w-[790px]"><THead><tr><TH>کنترل</TH><TH>وضعیت</TH><TH>دفتر کل</TH><TH>دفتر معین / شواهد</TH><TH>اختلاف</TH><TH>موارد باز</TH>{actions && <TH>رسیدگی</TH>}</tr></THead><tbody>{checks.map(check => <TR key={check.control} statistics={{ groups: [check.status] }}><TD className="font-medium">{controlLabels[check.control]}{check.coverage_limits.length > 0 && <p className="text-xs text-warning">{check.coverage_limits.map(coverageLabel).join('، ')}</p>}</TD><TD value={states[check.status]}><CheckBadge check={check}/></TD><TD>{money(check.ledger_irr)}</TD><TD>{money(check.subledger_irr)}</TD><TD>{money(check.difference_irr)}</TD><TD>{check.open_items === null ? 'نامشخص' : digits(check.open_items)}</TD>{actions && <TD>{actions(check)}</TD>}</TR>)}</tbody></Table>;
}
export function ClosePagination({ page, setPage, length }: { page: number; setPage: (page: number) => void; length: number }) {
  if (!page && length < 50) return null;
  return <div className="flex items-center gap-2"><Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>قبلی</Button><span className="text-sm text-muted">صفحه {digits(page + 1)}</span><Button variant="secondary" disabled={length < 50} onClick={() => setPage(page + 1)}>بعدی</Button></div>;
}
