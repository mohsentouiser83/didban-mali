import type { AccountLevel, DetailType, NormalBalance } from './api/chart';

export const levelLabels: Record<AccountLevel, string> = { group: 'گروه', general: 'کل', subsidiary: 'معین' };

export const balanceLabels: Record<NormalBalance, string> = { debit: 'بدهکار', credit: 'بستانکار', either: 'بدون ماهیت ثابت' };

export const detailLabels: Record<DetailType, string> = {
  any: 'تفصیلی',
  counterparty: 'طرف حساب',
  bank_account: 'حساب بانکی',
  cash_box: 'صندوق',
  employee: 'کارمند',
};

const templateLabels: Record<string, string> = {
  commercial: 'الگوی سرفصل بازرگانی',
  manual: 'تعریف دستی',
  custom: 'ورود از اکسل',
};

export function templateLabel(code: string): string {
  return templateLabels[code] ?? code;
}
