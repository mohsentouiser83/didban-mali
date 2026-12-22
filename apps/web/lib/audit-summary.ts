// Persian one-line summaries of access audit details. Unknown shapes produce
// no summary rather than raw data.

import { branchScopeLabels, permissionLabel, roleLabels } from './access-labels';
import type { AuditEvent, BranchScope, LegacyRole } from './api/types';
import { toPersianDigits } from './format';

type Detail = Record<string, unknown>;

const asRecord = (value: unknown): Detail | null =>
  value && typeof value === 'object' && !Array.isArray(value) ? (value as Detail) : null;

const accessNames = (value: unknown) => Array.isArray(value)
  ? value.map(asRecord).map((profile) => profile?.name).filter((name) => typeof name === 'string').join('، ') || 'بدون دسترسی'
  : null;
const role = (value: unknown) => (typeof value === 'string' && value in roleLabels ? roleLabels[value as LegacyRole] : null);
const scope = (value: unknown) =>
  typeof value === 'string' && value in branchScopeLabels ? branchScopeLabels[value as BranchScope] : null;
const active = (value: unknown) => (value === true ? 'فعال' : value === false ? 'غیرفعال' : null);
const effect = (value: unknown) => (value === 'allow' ? 'اجازهٔ فردی' : value === 'deny' ? 'منع فردی' : 'پیش‌فرض نقش');
const count = (value: unknown) => (Array.isArray(value) ? value.length.toLocaleString('fa-IR') : null);

function changes(before: Detail, after: Detail): string[] {
  const parts: string[] = [];
  const add = (label: string, format: (value: unknown) => string | null, key: string) => {
    if (JSON.stringify(before[key]) === JSON.stringify(after[key])) return;
    const from = format(before[key]);
    const to = format(after[key]);
    if (from && to) parts.push(`${label}: از ${from} به ${to}`);
  };
  add('نقش', role, 'role');
  add('دامنهٔ شعبه', scope, 'branch_scope');
  add('تعداد شعبه‌های مجاز', count, 'branch_ids');
  add('وضعیت', active, 'is_active');
  add('نام', (value) => (typeof value === 'string' ? `«${value}»` : null), 'name');
  return parts;
}

export function auditSummary(event: AuditEvent): string | null {
  const detail = event.detail;
  switch (event.event) {
    case 'member.added': {
      const parts = [accessNames(detail.profiles) ?? (role(detail.role) && `نقش ${role(detail.role)}`), scope(detail.branch_scope)].filter(Boolean);
      return parts.length ? parts.join('، ') : null;
    }
    case 'member.permission_changed': {
      if (typeof detail.module !== 'string' || typeof detail.action !== 'string') return null;
      return `${permissionLabel(detail.module, detail.action)}: از ${effect(detail.before)} به ${effect(detail.after)}`;
    }
    case 'access_profile.saved': {
      const after = asRecord(detail.after);
      if (!after || typeof after.name !== 'string') return null;
      const before = asRecord(detail.before);
      const oldCount = count(before?.permissions);
      const newCount = count(after.permissions);
      return oldCount === null ? `«${after.name}»، ${newCount} مجوز`
        : `«${after.name}»، تعداد مجوزها از ${oldCount} به ${newCount}`;
    }
    case 'member.profiles_changed': {
      const before = accessNames(detail.before_profiles);
      const after = accessNames(detail.after_profiles);
      return before !== null && after !== null ? `از ${before} به ${after}` : null;
    }
    case 'member.organizational_role_retired':
      return role(detail.legacy_role);
    case 'member.profiles_migrated':
      return 'انتقال مجوزهای قبلی';
    case 'member.updated':
    case 'branch.updated': {
      const before = asRecord(detail.before);
      const after = asRecord(detail.after);
      if (!before || !after) return null;
      return changes(before, after).join('؛ ') || null;
    }
    case 'branch.created':
      return typeof detail.name === 'string' ? `«${detail.name}»` : null;
    case 'company.created':
      return typeof detail.name === 'string' ? `«${detail.name}»` : null;
    case 'trade_order.draft_created': {
      const direction = detail.kind === 'purchase' ? 'خرید' : detail.kind === 'sale' ? 'فروش' : null;
      if (!direction || typeof detail.version !== 'number') return null;
      return `سفارش ${direction}، نسخهٔ ${toPersianDigits(String(detail.version))}`;
    }
    default:
      return null;
  }
}
