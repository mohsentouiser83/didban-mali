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

const actionLabels: Record<string, string> = {
  view: 'مشاهده',
  create: 'ایجاد',
  edit: 'ویرایش',
  delete: 'حذف',
  export: 'خروجی',
  approve: 'تأیید',
  post: 'ثبت قطعی',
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
  'branch_tax_unit.changed': 'تغییر واحد مالیاتی',
  'branch_insurance_unit.changed': 'تغییر واحد بیمه',
  'member.added': 'افزودن عضو',
  'member.updated': 'تغییر عضویت',
  'member.permission_changed': 'تغییر مجوز',
  'member.organizational_role_retired': 'حذف نقش سازمانی از عضویت',
  'member.profiles_migrated': 'انتقال دسترسی‌ها',
  'member.profiles_changed': 'تخصیص دسترسی',
  'access_profile.actions_migrated': 'به‌روزرسانی مجوزهای دسترسی',
  'access_profile.saved': 'ذخیرهٔ دسترسی',
  'trade_order.draft_created': 'ایجاد پیش‌نویس سفارش',
};

export const ACTION_ORDER = ['view', 'create', 'edit', 'delete', 'export', 'approve', 'post'] as const;

export function actionLabel(action: string): string {
  return actionLabels[action] ?? action;
}

export function eventLabel(event: string): string {
  return eventLabels[event] ?? event;
}

export function permissionLabel(label: string, action: string): string {
  return `${actionLabel(action)} ${label}`;
}
