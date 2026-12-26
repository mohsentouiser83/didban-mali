import type { ChartAccount } from '@/lib/api/chart';
import type { TreasuryDocument, TreasuryDocumentStatus } from '@/lib/api/treasury-documents';

export const operationLabels = {
  cash_count: 'شمارش صندوق',
  bank_fee: 'کارمزد بانکی',
  petty_funding: 'تأمین تنخواه (بایگانی)',
  petty_expense: 'هزینه از تنخواه',
  petty_return: 'برگشت مانده تنخواه',
};
export const documentStatusLabels: Record<TreasuryDocumentStatus, string> = {
  recorded: 'ثبت اولیه',
  balanced: 'مطابق دفتر',
  draft: 'پیش‌نویس سند',
  posted: 'ثبت قطعی',
  reversed: 'برگشت‌خورده',
};

export function adjustmentAccounts(accounts: ChartAccount[], side: 'debit' | 'credit') {
  return accounts.filter((account) => account.is_active && account.level === 'subsidiary' &&
    (account.normal_balance === side || account.normal_balance === 'either') && !account.code.startsWith('9') &&
    [account.detail1, account.detail2].every((detail) => !detail || (!detail.required && !['cash_box', 'bank_account', 'employee'].includes(detail.type))));
}

export const treasuryDocumentLabels: Record<TreasuryDocument['kind'], string> = {
  ...operationLabels,
  check_presentment: 'واگذاری چک به بانک',
  check_clearance: 'وصول یا پرداخت چک',
  loan_draw: 'دریافت تسهیلات',
  loan_payment: 'پرداخت قسط',
  guarantee_record: 'ثبت انتظامی ضمانت‌نامه',
  guarantee_release: 'آزادسازی ضمانت‌نامه',
  channel_payout: 'واریز تسویه کانال',
  channel_shortage: 'تعدیل کسری تسویه',
  channel_overage: 'ثبت اضافه واریز',
};
