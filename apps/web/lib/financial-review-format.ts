import { liquidityLabel } from '@/components/treasury/liquidity-shared';
import { workAmount } from '@/lib/finance-work-format';

export const amount = workAmount;
export const topicLabels = { margin: 'سود و حاشیهٔ سود', cash: 'نقدینگی', purchasing: 'ریسک پرداخت خرید', collections: 'ریسک وصول مطالبات' } as const;
export const cadenceLabels = { daily: 'روزانه', weekly: 'هفتگی', monthly: 'ماهانه' } as const;
export const explanationLabels: Record<string,string> = { available: 'در دسترس', limited: 'پوشش محدود', unavailable: 'ناموجود' };
export const effectLabels = { price: 'قیمت فروش', volume: 'حجم فروش', mix: 'ترکیب فروش', unit_cost: 'بهای واحد', assortment: 'ورود و خروج کالا‌ها' } as const;
export const priorityLabels: Record<string,string> = { verify_elapsed_promise: 'بررسی قول پرداخت گذشته', overdue: 'گذشته از سررسید', due_today: 'سررسید امروز', clarify_due_date: 'تعیین سررسید', scheduled: 'برنامه‌ریزی‌شده' };
export const financialLabels: Record<string,string> = {
  cash_account: 'حساب نقدی', open_invoice: 'صورت‌حساب باز', usable_cash_unavailable: 'ماندهٔ قابل استفاده قابل احراز نیست.', verified_cash_basis: 'مبنای نقد تأیید‌شده', expected_cash_date_unavailable: 'تاریخ جریان نقدی مورد انتظار نامشخص است.',
  cash_account_scope: 'دامنهٔ دسترسی حساب‌های نقدی محدود است.', receipt_invoice_scope: 'اطلاعات مطالبات در دامنهٔ مجاز نیست.', payment_invoice_scope: 'اطلاعات بدهی‌ها در دامنهٔ مجاز نیست.',
  income_period_unavailable: 'برای تاریخ مبنا دورهٔ مالی سود و زیان در دسترس نیست.', monthly_control_period_unavailable: 'دورهٔ مالی کنترل‌های ماهانه مشخص نیست.',
  purchase_budget_scope_unavailable: 'بودجهٔ خرید در دامنهٔ مجاز نیست.', approved_purchase_budget_unavailable: 'بودجهٔ مصوب خرید در دسترس نیست.', close_blocker_scope_unavailable: 'کنترل‌های پایان دوره در دامنهٔ مجاز نیست.',
  production_cost_variance: 'اطلاعات انحراف بهای تولید در دسترس نیست.', work_in_progress: 'اطلاعات کالای در جریان ساخت در دسترس نیست.', waste_and_capacity: 'اطلاعات ضایعات و ظرفیت تولید در دسترس نیست.',
  source_scope_unavailable: 'دسترسی لازم به منبع وجود ندارد.', missing_period: 'بخشی از بازه فاقد دورهٔ مالی است.', price_volume_mix_not_attributed: 'اثر قیمت، حجم و ترکیب فروش در این نتیجه تفکیک نشده است.',
  uninvoiced_purchase_commitments_excluded: 'تعهد خرید بدون صورت‌حساب از این مانده خارج است.', gross_margin_excludes_operating_fees: 'هزینه‌های عملیاتی و کارمزد‌های خارج از بهای فروش در سود ناخالص منظور نشده‌اند.',
  gross_cost_basis: 'ارزش ناخالص بر مبنای بهای ثبت‌شده است.', stock_in_transit_excluded: 'کالای در راه از این تحلیل خارج است.', cash_realization_unestimated: 'زمان و مبلغ تبدیل موجودی به وجه نقد برآورد نشده است.',
  open_receivables: 'مطالبات باز', open_payables: 'بدهی‌های باز', owned_stock_gross_value: 'ارزش ناخالص موجودی ملکی',
  posted_open_invoice_balance: 'ماندهٔ صورت‌حساب ثبت‌شده', owned_recorded_stock_at_cost: 'موجودی ملکی به بهای ثبت‌شده',
  management_presentation: 'مبنای مدیریتی دفتر کل. افشا‌های قانونی و تأیید حسابرس پوشش داده نشده‌اند.',
  initial_delivery_cost_basis: 'بهای اولیهٔ تحویل بر مبنای مصرف موجودی', embedded_discounts_in_recorded_prices: 'تخفیف مستتر در قیمت فروش در اثر قیمت لحاظ می‌شود.', booked_discounts_account_60103: 'تخفیف مستقل ثبت‌شده در حساب ۶۰۱۰۳',
  some_delivery_evidence_unavailable: 'شواهد بخشی از تحویل‌ها در دسترس نیست.', unallocated_sales_returns: 'بخشی از برگشت‌ها فاقد تخصیص قابل تطبیق است.', unassigned_sales_channels: 'کانال فروش بخشی از سفارش‌ها ثبت نشده است.', collection_scope_unavailable: 'دسترسی به ماندهٔ مطالبات وجود ندارد.', collection_due_dates_unavailable: 'سررسید بخشی از مطالبات ثبت نشده است.', idle_stock_value_unavailable: 'ارزش موجودی کم‌گردش در دسترس نیست.',
  branch_filter: 'محدود به شعبهٔ انتخابی',
  comparable: 'قابل مقایسه', current_only: 'فقط بازهٔ جاری', comparison_only: 'فقط بازهٔ مقایسه',
  booked_discount: 'تخفیف ثبت‌شده', sales_return: 'برگشت فروش', late_purchase_cost: 'اصلاح بهای خرید', other_ledger: 'سایر تغییرات دفتر',
  different_period_durations: 'طول بازه‌های مقایسه متفاوت است.', overlapping_periods: 'بازه‌های مقایسه هم‌پوشانی دارند.', different_branch_scopes: 'دامنهٔ شعبه‌های دو بازه متفاوت است.',
  quote_quantity_held_constant: 'مقدار پیشنهاد فروش در سناریو‌ها ثابت فرض شده است.', taxes_fees_and_cash_timing_unestimated: 'مالیات، کارمزد و زمان وصول برآورد نشده است.', unit_cost_assumed: 'بهای واحد، فرض وارد‌شده است.', unit_cost_unavailable: 'بهای واحد برآورد نشده است.',
  live_stock_position: 'مبنای تحلیل موقعیت موجودی جاری است.', supplier_prices_and_transfer_timing_are_assumptions: 'قیمت تأمین‌کننده و زمان انتقال فرضی است.', unconfirmed_demand_excluded: 'تقاضای تأیید‌نشده لحاظ نشده است.', existing_transit_arrivals_undated: 'زمان رسیدن موجودی در راه مشخص نیست.', cash_payment_dates_unestimated: 'زمان پرداخت وجه برآورد نشده است.',
  purchase: 'خرید', transfer_then_purchase: 'انتقال و سپس خرید', pause_purchase: 'توقف خرید',
  available: 'در دسترس', in_transit: 'در راه', quarantined: 'قرنطینه',
};
export function reviewLabel(key: string) {
  return financialLabels[key] ?? priorityLabels[key] ?? liquidityLabel(key);
}

export function evidenceLocation(companyId: string, path: string, sourceId?: string | null): string | null {
  const prefix = `/api/companies/${companyId}/`;
  if (!path.startsWith(prefix)) return null;
  const [rest, rawQuery = ''] = path.slice(prefix.length).split('?', 2);
  const params = new URLSearchParams(rawQuery);
  const base = `/companies/${companyId}`;
  const journal = /^journals\/([\w-]+)(?:\/versions\/(\d+))?$/.exec(rest);
  if (journal) return `${base}/journals/${journal[1]}${journal[2] ? `?version=${journal[2]}` : ''}`;
  const trade = /^trade\/(purchase|sale)\/orders\/([\w-]+)\/documents\/(movement|invoice)\/([\w-]+)(?:\/posting)?$/.exec(rest);
  if (trade) return `${base}/${trade[1] === 'sale' ? 'sales' : 'purchases'}/${trade[2]}/documents/${trade[3]}/${trade[4]}`;
  if (rest === 'liquidity/forecast') return `${base}/treasury/liquidity/forecast?${params}`;
  if (rest === 'liquidity/balances') return `${base}/treasury/liquidity?${params}`;
  if (rest === 'reconciliation/open-items') {
    const next = new URLSearchParams({ account: params.get('bank_account_id') ?? '', through: params.get('through_value_date') ?? '' });
    return `${base}/reconciliation?${next}`;
  }
  const open = /^settlements\/(receipt|payment)\/open-items(?:\/([\w-]+)\/payment-promises)?$/.exec(rest);
  if (open) {
    if (open[2] || sourceId) params.set('invoice', open[2] ?? sourceId!);
    return `${base}/treasury/${open[1] === 'receipt' ? 'receivables' : 'payables'}?${params}`;
  }

  if (rest === 'inventory/cardex') { params.set('view','cardex'); return `${base}/inventory?${params}`; }
  if (rest === 'stage2/replenishment/preview' || rest === 'stage2/replenishment/transfer-preview') { params.set('view','planning'); return `${base}/inventory?${params}`; }
  if (/^trade\/sale\/quotes\/[\w-]+$/.test(rest)) return `${base}/sales/quotes?quote=${rest.split('/').at(-1)}`;
  if (rest === 'financial-review/collections-priority' || rest === 'financial-review/idle-stock' || rest === 'financial-review/margin-variance') {
    params.set('view', rest.split('/').at(-1)!);
    return `${base}/reports/financial-review?${params}`;
  }
  if (/^budgets\/purchases\/\d+\/variance$/.test(rest)) { params.set('fiscal_year',rest.split('/')[2]);return `${base}/budgets?${params}`; }
  return null;
}

export function evidenceKind(companyId: string, path: string) {
  const creditPrefix=`/api/companies/${companyId}/stage2/credit-snapshot?`;
  if(path.startsWith(creditPrefix)) return 'credit';
  const prefix = `/api/companies/${companyId}/standard-reports/`;
  if (!path.startsWith(prefix)) return null;
  const rest = path.slice(prefix.length).split('?')[0];
  return /^[\w-]+$/.test(rest) ? 'report' : /^[\w-]+\/accounts\/[\w-]+\/evidence$/.test(rest) ? 'account' : null;
}

export function exportHref(companyId: string, path: string, version: string, format: 'xlsx' | 'pdf') {
  if (!path.startsWith(`/api/companies/${companyId}/financial-review/`)) return '#';
  const [base, raw = ''] = path.split('?', 2);
  const params = new URLSearchParams(raw);
  params.set('source_version', version);
  params.set('format', format);
  return `${base}?${params}`;
}
