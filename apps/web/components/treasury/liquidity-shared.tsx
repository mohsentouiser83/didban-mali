import { formatOrderAmount } from '@/lib/trade-orders';
import type { Icon } from '@solar-icons/react/lib/types';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { CashOutIcon as CashRegisterIcon } from '@solar-icons/react/line-duotone/cash-out';
import { LockIcon } from '@solar-icons/react/line-duotone/lock';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { MetricCard, MetricGrid } from '@/components/ui/metric-card';
import { MetricNumber } from '@/components/ui/metric-number';
import { formatJournalAmount } from '@/lib/journal-format';
import type { CashPosition } from '@/lib/api/liquidity';

const labels: Record<string,string> = {
  verified: 'تأیید‌شده', derived_from_verification: 'محاسبه‌شده از مانده تأیید‌شده',
  missing_verification: 'فاقد تأیید مانده', stale_verification: 'تأیید مانده قدیمی',
  ledger_changed: 'دفتر پس از تأیید تغییر کرده', missing_account_mapping: 'حساب دفتر تعریف نشده',
  unsupported_currency: 'ارز خارج از پوشش', unreconciled_bank_activity: 'گردش بانکی مغایرت‌گیری نشده',
  ledger_period_unavailable: 'دوره دفتر در دسترس نیست', restricted_balance_needs_review: 'مبلغ مسدود نیاز به بررسی دارد',
  unresolved_cash_drivers: 'جریان‌های نقدی تعیین‌تکلیف‌نشده', payroll_tax_and_insurance_remittances: 'زمان پرداخت مالیات حقوق و بیمه در پوشش پیش‌بینی نیست', production_cash_schedule: 'برنامه نقدی تولید در دسترس نیست', manufacturing_cash_drivers_unavailable: 'جریان نقدی تولید در دسترس نیست',
  recorded_lines_matched: 'گردش ثبت‌شده تطبیق یافته', open_items: 'اقلام باز', explained_items: 'اقلام توضیح‌داده‌شده', no_statement_lines: 'بدون ردیف صورت‌حساب',
  no_cash_accounts: 'حساب نقدی تعریف نشده', branch_scope: 'پوشش محدود به شعب مجاز', confidential_scope: 'پوشش محدود به دسترسی اطلاعات محرمانه',
  missing_due_date: 'فاقد سررسید', insufficient_receipt_history: 'سابقه دریافت ناکافی', expected_date_elapsed: 'تاریخ مورد انتظار گذشته',
  foreign_currency_cash_amount_unavailable: 'مبلغ ریالی نامشخص', purchase_payment_schedule_unavailable: 'زمان پرداخت خرید نامشخص',
  channel_payout_schedule_unavailable: 'زمان تسویه کانال نامشخص', transfer_arrival_date_unavailable: 'زمان رسیدن انتقال نامشخص',
  customer_invoice:'مطالبه مشتری', supplier_invoice:'بدهی تأمین‌کننده', incoming_check:'چک دریافتی', outgoing_check:'چک پرداختی',
  loan_installment:'قسط تسهیلات', wages_due:'حقوق پرداختنی', purchase_commitment:'تعهد خرید', channel_receipt:'دریافت کانال', transfer_in_transit:'انتقال در راه',
};
export const liquidityLabel = (value:string) => labels[value] ?? value;
export const money = (value:string|null|undefined) => value == null ? 'نامشخص' : formatOrderAmount(value);
export function MoneyMetric({ value }: { value: string | null | undefined }) {
  if (value == null) return 'نامشخص';
  return <span><MetricNumber value={formatJournalAmount(value, 'IRR')} /> ریال</span>;
}
export function MoneyCard({ label, icon, value }: { label: string; icon: Icon; value: string | null }) {
  return <MetricCard label={label} icon={icon} value={money(value)}>
    <MoneyMetric value={value} />
  </MetricCard>;
}
export const liquidityModules = ['treasury','reports','reconciliation','bank_accounts','cashboxes'];
export function CashSummary({ position }: { position: CashPosition }) {
  return <MetricGrid>
    <MoneyCard label="وجه قابل استفاده" icon={WalletIcon} value={position.usable_irr} />
    <MoneyCard label="مانده بانک" icon={BankIcon} value={position.bank_irr} />
    <MoneyCard label="مانده صندوق" icon={CashRegisterIcon} value={position.cash_irr} />
    <MoneyCard label="وجه مسدود" icon={LockIcon} value={position.restricted_irr} />
  </MetricGrid>;
}
export function Coverage({ limits }: { limits: string[] }) {
  if (!limits.length) return null;
  return <ul className="grid gap-1 rounded-control bg-warning-soft p-3 text-sm text-warning">{limits.map(limit=><li key={limit}>{liquidityLabel(limit)}</li>)}</ul>;
}
