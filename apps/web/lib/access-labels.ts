// Persian labels for roles, modules, actions, and access audit events.

import type { BranchScope, CompanyProfile, LegacyRole } from './api/types';

export const roleLabels: Record<LegacyRole, string> = {
  finance_manager: 'مدیر مالی',
  advisor: 'مشاور مالی',
  owner: 'مالک',
  viewer: 'مشاهده‌گر',
};

export const profileLabels: Record<CompanyProfile, string> = {
  commercial: 'بازرگانی',
  manufacturing: 'تولیدی',
};

export const branchScopeLabels: Record<BranchScope, string> = {
  all: 'همهٔ شعبه‌ها',
  selected: 'شعبه‌های انتخاب‌شده',
};

const moduleLabels: Record<string, string> = {
  fixed_assets: 'دارایی‌های ثابت',
  budgets: 'بودجه',
  tax: 'مالیات',
  members: 'اعضا و دسترسی',
  branches: 'شعبه‌ها',
  company_settings: 'تنظیمات شرکت',
  chart_of_accounts: 'سرفصل حساب‌ها',
  periods: 'دوره‌های مالی',
  journals: 'اسناد حسابداری',
  purchasing: 'خرید',
  sales: 'فروش',
  inventory: 'موجودی انبار',
  settlements: 'اسناد دریافت و پرداخت',
  treasury: 'عملیات دریافت و پرداخت',
  reconciliation: 'مغایرت‌گیری',
  reports: 'گزارش‌ها',
  payroll: 'حقوق و دستمزد',
  counterparties: 'طرف‌های حساب',
  items: 'کالا‌ها',
  warehouses: 'انبار‌ها',
  bank_accounts: 'حساب‌های بانکی',
  cashboxes: 'صندوق‌ها',
  dimensions: 'ابعاد تحلیلی',
};

const actionLabels: Record<string, string> = {
  view: 'مشاهده',
  create: 'ایجاد',
  edit: 'ویرایش',
  delete: 'حذف',
  import: 'ورود از فایل',
  export: 'خروجی',
  approve: 'تأیید',
  post: 'ثبت قطعی',
  approve_discount: 'تأیید تخفیف',
  approve_commission: 'تأیید پورسانت',
};

const eventLabels: Record<string, string> = {
  'installation.bootstrapped': 'راه‌اندازی اولیه',
  'user.created': 'ساخت کاربر',
  'user.locked': 'قفل شدن حساب',
  'session.created': 'ورود',
  'session.revoked': 'خروج',
  'company.created': 'ساخت شرکت',
  'branch.created': 'ساخت شعبه',
  'branch.updated': 'ویرایش شعبه',
  'member.added': 'افزودن عضو',
  'member.updated': 'تغییر عضویت',
  'member.permission_changed': 'تغییر مجوز',
  'member.organizational_role_retired': 'حذف نقش سازمانی از عضویت',
  'member.profiles_migrated': 'انتقال دسترسی‌ها',
  'member.profiles_changed': 'تخصیص دسترسی',
  'access_profile.saved': 'ذخیرهٔ دسترسی',
  'trade_order.draft_created': 'ایجاد پیش‌نویس سفارش',
};

export const ACTION_ORDER = ['view', 'create', 'edit', 'delete', 'import', 'export', 'approve', 'post', 'approve_discount', 'approve_commission'] as const;

export function moduleLabel(module: string): string {
  return moduleLabels[module] ?? module;
}

export function actionLabel(action: string): string {
  return actionLabels[action] ?? action;
}

export function eventLabel(event: string): string {
  return eventLabels[event] ?? event;
}

export function permissionLabel(module: string, action: string): string {
  return `${actionLabel(action)} ${moduleLabel(module)}`;
}
