// Shared navigation catalog for the gear menu. Each entry is a dedicated,
// authorized route; entries appear only when the caller holds the permission
// the server enforces for that route. Categories follow AGENTS.md.

export type SettingsCategoryId = 'accounting' | 'files_sources' | 'automation_ai' | 'company_users';

export type SettingsEntry = {
  id: string;
  category: SettingsCategoryId;
  label: string;
  description: string;
  keywords: string[];
  permission: readonly [module: string, action: string];
  path: string;
};

export const settingsCategories: { id: SettingsCategoryId; label: string }[] = [
  { id: 'accounting', label: 'حسابداری' },
  { id: 'files_sources', label: 'فایلها و منابع' },
  { id: 'automation_ai', label: 'خودکارسازی و هوش مصنوعی' },
  { id: 'company_users', label: 'شرکت و کاربران' },
];

export const settingsEntries: SettingsEntry[] = [
  {
    id: 'members',
    category: 'company_users',
    label: 'اعضا و دسترسیها',
    description: 'نقش، دامنهٔ شعبه و مجوزهای هر عضو',
    keywords: ['کاربر', 'نقش', 'مجوز', 'دسترسی', 'عضو'],
    permission: ['members', 'view'],
    path: 'settings/members',
  },
  {
    id: 'branches',
    category: 'company_users',
    label: 'شعبهها',
    description: 'شعبههای شرکت و وضعیت فعالبودن آنها',
    keywords: ['شعبه', 'نمایندگی', 'فروشگاه'],
    permission: ['branches', 'view'],
    path: 'settings/branches',
  },
  {
    id: 'access-audit',
    category: 'company_users',
    label: 'سابقهٔ تغییر دسترسی',
    description: 'چه کسی و چه زمانی عضویت یا مجوزی را تغییر داد',
    keywords: ['ممیزی', 'سابقه', 'تاریخچه', 'لاگ'],
    permission: ['members', 'view'],
    path: 'settings/access-audit',
  },
];

export function settingsHref(companyId: string, entry: SettingsEntry): string {
  return `/companies/${companyId}/${entry.path}`;
}

export function findSettingsEntry(id: string): SettingsEntry {
  const entry = settingsEntries.find((item) => item.id === id);
  if (!entry) throw new Error(`unknown settings entry ${id}`);
  return entry;
}
