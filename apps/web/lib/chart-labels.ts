// Persian labels for chart labels (D25). Role labels are the approved titles
// of each role's account in the commercial chart template.

import type { AccountLevel, DetailType, NormalBalance } from './api/chart';

export const levelLabels: Record<AccountLevel, string> = { group: 'گروه', general: 'کل', subsidiary: 'معین' };

export const balanceLabels: Record<NormalBalance, string> = { debit: 'بدهکار', credit: 'بستانکار', either: 'بدون ماهیت ثابت' };

export const detailLabels: Record<DetailType, string> = {
  counterparty: 'طرف حساب',
  bank_account: 'حساب بانکی',
  cash_box: 'صندوق',
  employee: 'کارمند',
};

export const roleLabels: Record<string, string> = {
  cash: "صندوق",
  petty_cash: "تنخواه‌گردان",
  bank: "بانک",
  cash_in_transit: "وجوه در راه",
  short_term_deposit: "سپرده‌های کوتاه‌مدت بانکی",
  receivable_trade: "حساب‌های دریافتنی تجاری",
  notes_receivable: "اسناد دریافتنی تجاری",
  notes_in_collection: "اسناد در جریان وصول",
  receivable_allowance: "کاهش ارزش دریافتنی‌ها",
  input_vat: "مالیات بر ارزش افزودهٔ خرید",
  prepaid_tax: "پیش‌پرداخت مالیات",
  employee_advance: "وام و مساعدهٔ کارکنان",
  inventory: "موجودی کالای تجاری",
  goods_received_not_invoiced: "کالای دریافت‌شده بدون فاکتور",
  unbilled_sales: "دارایی قرارداد فروش بدون فاکتور",
  billed_delivery_obligation: "تعهد تحویلِ صورتحساب‌شده",
  goods_in_transit: "کالای در راه",
  consigned_out: "کالای امانی ما نزد دیگران",
  inventory_writedown: "کاهش ارزش موجودی کالا",
  supplier_advance: "پیش‌پرداخت خرید کالا و خدمات",
  prepaid_expense: "پیش‌پرداخت هزینه‌ها",
  foreign_orders: "سفارش‌های خارجی در جریان",
  asset_under_construction: "دارایی‌های در جریان تکمیل",
  long_term_investment: "سرمایه‌گذاری‌های بلند‌مدت",
  deposit_paid: "سپرده‌ها و ودیعه‌های پرداختی",
  payable_trade: "حساب‌های پرداختنی تجاری",
  notes_payable: "اسناد پرداختنی تجاری",
  output_vat: "مالیات بر ارزش افزودهٔ فروش",
  payroll_tax_payable: "مالیات حقوق پرداختنی",
  insurance_payable: "حق بیمهٔ پرداختنی",
  payroll_payable: "حقوق و دستمزد پرداختنی",
  withholding_tax_payable: "مالیات تکلیفی پرداختنی",
  deposit_received: "سپرده‌ها و ضمانت‌های دریافتی",
  customer_advance: "پیش‌دریافت فروش کالا و خدمات",
  income_tax_provision: "ذخیرهٔ مالیات بر درآمد",
  accrued_expense: "هزینه‌های تحقق‌یافتهٔ پرداخت‌نشده",
  short_term_loan: "تسهیلات مالی کوتاه‌مدت",
  dividend_payable: "سود سهام پرداختنی",
  long_term_loan: "تسهیلات مالی بلند‌مدت",
  severance_provision: "ذخیرهٔ مزایای پایان خدمت کارکنان",
  capital: "سرمایهٔ ثبت‌شده",
  owner_current: "حساب جاری شرکا یا مالک",
  legal_reserve: "اندوختهٔ قانونی",
  retained_earnings: "سود (زیان) انباشته",
  prior_period_adjustments: "تعدیلات سنواتی",
  income_summary: "خلاصهٔ سود و زیان",
  opening_balance: "تراز افتتاحیه",
  sales_revenue: "فروش کالا",
  sales_returns: "برگشت از فروش",
  sales_discounts: "تخفیفات فروش",
  service_revenue: "درآمد ارائهٔ خدمات",
  interest_income: "سود سپرده‌های بانکی",
  fx_gain: "سود تسعیر و تسویهٔ ارز",
  asset_disposal_gain: "سود فروش دارایی‌های ثابت",
  cogs: "بهای تمام‌شدهٔ کالای فروش‌رفته",
  inventory_shrinkage: "کسری و ضایعات عادی انبار",
  service_cost: "بهای تمام‌شدهٔ خدمات ارائه‌شده",
  selling_freight: "حمل‌ونقل و ارسال فروش",
  channel_fees: "کارمزد کانال‌های فروش و کارت‌خوان",
  sales_commission: "پورسانت فروش",
  payroll_expense: "حقوق و دستمزد",
  employer_insurance: "بیمهٔ سهم کارفرما",
  severance_expense: "مزایای پایان خدمت",
  depreciation_expense: "استهلاک",
  bad_debt_expense: "هزینهٔ مطالبات مشکوک‌الوصول",
  interest_expense: "سود و کارمزد تسهیلات",
  bank_fees: "کارمزد خدمات بانکی",
  fx_loss: "زیان تسعیر و تسویهٔ ارز",
  inventory_writedown_expense: "زیان کاهش ارزش موجودی کالا",
  asset_disposal_loss: "زیان فروش دارایی‌های ثابت",
  income_tax_expense: "هزینهٔ مالیات بر درآمد",
  guarantee_given: "اسناد تضمینی ما نزد دیگران",
  guarantee_given_contra: "طرف حساب اسناد تضمینی ما",
  guarantee_received: "اسناد تضمینی دیگران نزد ما",
  guarantee_received_contra: "طرف حساب اسناد تضمینی دیگران",
  consigned_in: "کالای امانی دیگران نزد ما",
  consigned_in_contra: "طرف حساب کالای امانی دیگران",
};

const templateLabels: Record<string, string> = {
  commercial: 'الگوی سرفصل بازرگانی',
  manual: 'تعریف دستی',
  custom: 'ورود از اکسل',
};

export function templateLabel(code: string): string {
  return templateLabels[code] ?? code;
}

export function roleLabel(role: string): string {
  return roleLabels[role] ?? role;
}
