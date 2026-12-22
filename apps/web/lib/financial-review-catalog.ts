import type { Cadence } from '@/lib/api/financial-review';

export type FinancialReviewViewId = Cadence | 'readiness' | 'explanations' | 'margin' | 'margin-variance' | 'profitability' | 'collections-priority' | 'idle-stock' | 'replenishment' | 'discount';

export function financialReviewOptions(profile: string, can: (module: string, action: string) => boolean): { value: FinancialReviewViewId; label: string }[] {
  const commercial=profile==='commercial';
  const delivery=commercial&&['sales','inventory','journals','reports'].every(module=>can(module,'view'));
  const collections=['sales','settlements','counterparties','reports'].every(module=>can(module,'view'));
  return [
    {value:'daily',label:'مرور روزانه'},{value:'weekly',label:'مرور هفتگی نقدینگی'},{value:'monthly',label:'مرور ماهانه'},{value:'readiness',label:'آمادگی داده‌ها'},{value:'explanations',label:'توضیح مالی'},{value:'margin',label:'مقایسهٔ سود ناخالص'},
    ...(delivery?[{value:'margin-variance' as const,label:'تفکیک تغییرات فروش'},{value:'profitability' as const,label:'سودآوری تفکیکی'}]:[]),
    ...(collections?[{value:'collections-priority' as const,label:'اولویت وصول مطالبات'}]:[]),
    ...(commercial&&can('inventory','view')?[{value:'idle-stock' as const,label:'موجودی کم‌گردش'}]:[]),
    ...(commercial&&can('inventory','view')&&can('purchasing','view')?[{value:'replenishment' as const,label:'سناریوی تأمین کالا'}]:[]),
    ...(commercial&&can('sales','view')?[{value:'discount' as const,label:'سناریوی تخفیف فروش'}]:[]),
  ];
}
