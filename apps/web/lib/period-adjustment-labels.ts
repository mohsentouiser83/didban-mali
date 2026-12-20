import type { PeriodAdjustmentKind } from '@/lib/api/journals';

export const adjustmentLabels:Record<PeriodAdjustmentKind,string>={expense_accrual:'هزینه تحقق‌یافته پرداخت‌نشده',income_accrual:'درآمد تحقق‌یافته دریافت‌نشده',provision:'ذخیره',period_adjustment:'تعدیل دوره',prepayment_recognition:'شناسایی هزینه پیش‌پرداخت'};
