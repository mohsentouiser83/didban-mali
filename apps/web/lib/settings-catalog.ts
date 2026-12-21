import type { CompanyAccess } from './api/types';
import { masterDataKind, type MasterKind } from './api/master-data';

// Shared navigation catalog for the gear menu. Each entry is a dedicated,
// authorized route; entries appear only when the caller holds the permission
// the server enforces for that route. Categories follow AGENTS.md.

// Accept the same navigation query with a space, half-space, or joined spelling.
export function normalizeNavigationSearch(value: string): string {
  return value.replace(/ي/g, 'ی').replace(/ك/g, 'ک').replace(/[\s\u200c]+/g, '').toLowerCase();
}

export type SettingsCategoryId = 'accounting' | 'master_data' | 'analytical_dimensions' | 'company_users' | 'files_sources' | 'automation_ai' | 'connections';

export type SettingsEntry = {
  id: string;
  category: SettingsCategoryId;
  label: string;
  description: string;
  keywords: string[];
  permission?: readonly [module: string, action: string];
  path: string;
  allBranches?: boolean;
  installationAdmin?: boolean;
};

export const settingsCategories: { id: SettingsCategoryId; label: string }[] = [
  { id: 'accounting', label: 'حسابداری' },
  { id: 'master_data', label: 'اطلاعات پایه' },
  { id: 'analytical_dimensions', label: 'ابعاد تحلیلی' },
  { id: 'company_users', label: 'شرکت و کاربران' },
  { id: 'files_sources', label: 'فایل‌ها و منابع' },
  { id: 'automation_ai', label: 'خودکارسازی و هوش مصنوعی' },
  { id: 'connections', label: 'اتصالات' },
];

export const settingsEntries: SettingsEntry[] = [
  {
    id: 'model-usage', category: 'automation_ai', label: 'سهمیهٔ هوش مصنوعی',
    description: 'مصرف و سهمیهٔ روزانه', keywords: ['هوش مصنوعی', 'مدل', 'مصرف', 'سهمیه'],
    permission: ['company_settings', 'view'], path: 'settings/model-usage', allBranches: true, installationAdmin: true,
  },
  {
    id: 'finance-automation', category: 'automation_ai', label: 'خودکارسازی مالی',
    description: 'برنامه‌های تکرار‌شونده، ارجاع کار، یادآوری و تاریخچهٔ اجرا', keywords: ['اتوماسیون', 'قاعده', 'یادآوری', 'تأیید', 'زمان‌بندی'],
    permission: ['reports', 'view'], path: 'settings/finance-automation',
  },
  {
    id: 'messenger-connections', category: 'connections', label: 'اتصالات پیام‌رسان',
    description: 'اتصال شخصی تلگرام و بله به شرکت', keywords: ['پیام‌رسان', 'تلگرام', 'بله', 'ربات', 'کد اتصال'],
    permission: ['reports', 'view'], path: 'settings/connections',
  },
  ...(Object.keys(masterDataKind) as MasterKind[]).filter(kind => kind !== 'employee').map((kind): SettingsEntry => ({
    id: kind,
    category: masterDataKind[kind].module === 'dimensions' ? 'analytical_dimensions' : 'master_data',
    label: masterDataKind[kind].plural,
    description: masterDataKind[kind].description,
    keywords: [masterDataKind[kind].label],
    permission: [masterDataKind[kind].module, 'view'],
    path: `settings/master-data/${kind}`,
  })),
  {
    id: 'pricing', category: 'master_data', label: 'قیمت‌گذاری',
    description: 'قواعد قیمت فروش کالا، گروه قیمت، شعبه، کانال و قرارداد',
    keywords: ['قیمت کالا', 'قیمت فروش', 'عمده فروشی', 'خرده فروشی', 'حاشیه سود'],
    permission: ['sales', 'view'], path: 'settings/pricing',
  },
  {
    id: 'customer-credit', category: 'master_data', label: 'مدیریت اعتبار مشتریان',
    description: 'سقف اعتبار اختصاصی مشتری و سقف گروه اعتباری',
    keywords: ['سقف اعتبار', 'سقف گروه اعتباری', 'فروش', 'اعتبار مشتری'],
    permission: ['sales', 'view'], path: 'settings/customer-credit',
  },
  {
    id: 'chart-of-accounts',
    category: 'accounting',
    label: 'سرفصل حساب‌ها',
    description: 'گروه، کل و معین حساب‌ها با ماهیت و تفصیلی‌های هر معین',
    keywords: ['تنظیمات سرفصل‌ها', 'سرفصل', 'کدینگ', 'حساب', 'معین', 'کل', 'گروه', 'تفصیلی', 'ماهیت'],
    permission: ['chart_of_accounts', 'view'],
    path: 'settings/chart-of-accounts',
  },
  {
    id: 'account-roles',
    category: 'accounting',
    label: 'حساب‌های پیش‌فرض عملیات',
    description: 'حساب معینی که هر عملیات، مثل فروش، خرید یا دریافت، به‌طور پیش‌فرض به کار می‌برد',
    keywords: ['نقش', 'حساب پیش‌فرض', 'معین', 'فروش', 'خرید', 'مالیات', 'صندوق', 'بانک'],
    permission: ['chart_of_accounts', 'view'],
    path: 'settings/account-roles',
  },
  {
    id: 'periods',
    category: 'accounting',
    label: 'دوره‌های مالی',
    description: 'تعریف سال مالی، بستن و بازگشایی دوره',
    keywords: ['سال مالی', 'دوره مالی', 'قفل', 'بستن', 'بازگشایی'],
    permission: ['periods', 'view'],
    path: 'settings/periods',
  },
  {
    id: 'vat-rules', category: 'accounting', label: 'نرخ‌ها و معافیت‌های ارزش افزوده',
    description: 'قواعد مؤثر مالیاتی خرید و فروش و نسخه‌های تأییدشده',
    keywords: ['مالیات', 'ارزش افزوده', 'نرخ', 'معافیت'],
    permission: ['tax', 'view'], path: 'settings/vat-rules',
  },
  {
    id: 'currencies',
    category: 'accounting',
    label: 'ارز‌ها و منابع نرخ',
    description: 'ارز‌های شرکت و منبع پیش‌فرض نرخ هر ارز',
    keywords: ['ارز', 'نرخ تسعیر', 'منبع نرخ'],
    permission: ['company_settings', 'view'],
    path: 'settings/currencies',
  },
  {
    id: 'company-profile',
    category: 'company_users',
    label: 'مشخصات شرکت',
    description: 'هویت حقوقی و مالیاتی، نشانی، واحد نمایش مبلغ و آغاز سال مالی',
    keywords: ['تنظیمات شرکت', 'شرکت', 'شناسه ملی', 'کد اقتصادی', 'سال مالی', 'ریال', 'تومان', 'نشانی', 'هویت'],
    permission: ['company_settings', 'view'],
    path: 'settings/company',
  },
  {
    id: 'numbering',
    category: 'company_users',
    label: 'شماره‌گذاری اسناد',
    description: 'پیشوند و تعداد رقم شمارهٔ هر نوع سند در هر سال مالی',
    keywords: ['شماره', 'سریال', 'پیشوند', 'فاکتور', 'سند', 'سال مالی'],
    permission: ['company_settings', 'view'],
    path: 'settings/numbering',
  },
  {
    id: 'document-templates',
    category: 'company_users',
    label: 'سربرگ و قالب اسناد',
    description: 'عنوان، لوگو، هویت مالیاتی و پانویس اسناد چاپی',
    keywords: ['قالب', 'سربرگ', 'چاپ', 'لوگو', 'پانویس', 'فاکتور', 'PDF'],
    permission: ['company_settings', 'view'],
    path: 'settings/templates',
  },
  {
    id: 'tax-units',
    category: 'company_users',
    label: 'واحد‌های مالیاتی شعبه',
    description: 'کد شعبهٔ مالیاتی و نشانی شعبه‌هایی که جداگانه ثبت شده‌اند',
    keywords: ['مالیات', 'کد شعبه', 'شعبه مالیاتی', 'سامانه مودیان', 'نشانی'],
    permission: ['company_settings', 'view'],
    path: 'settings/tax-units',
  },
  {
    id: 'members',
    category: 'company_users',
    label: 'اعضا و دسترسی‌ها',
    description: 'نقش، دامنهٔ شعبه و مجوز‌های هر عضو',
    keywords: ['کاربر', 'نقش', 'مجوز', 'دسترسی', 'عضو'],
    permission: ['members', 'view'],
    path: 'settings/members',
  },
  {
    id: 'branches',
    category: 'company_users',
    label: 'شعبه‌ها',
    description: 'شعبه‌های شرکت و وضعیت فعال بودن آن‌ها',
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

export function settingsEntryAllowed(entry: SettingsEntry, can: (module: string, action: string) => boolean, access?: CompanyAccess) {
  if (entry.id === 'pricing' && !can('items', 'view')) return false;
  if (entry.id === 'customer-credit' && access?.branch_scope !== 'all' && !can('counterparties', 'view')) return false;
  return !!access && (!entry.permission || can(...entry.permission)) && (!entry.allBranches || access?.branch_scope === 'all') && (!entry.installationAdmin || access?.is_installation_admin === true);
}

export const accountingConfiguration = [findSettingsEntry('chart-of-accounts'), findSettingsEntry('account-roles')];
export const companyConfiguration = ['company-profile', 'numbering', 'document-templates', 'tax-units'].map(findSettingsEntry);

export function visibleSettingsCategories(can: (module: string, action: string) => boolean, access?: CompanyAccess) {
  return settingsCategories.map(category => ({
    ...category,
    entries: settingsEntries.filter(entry => entry.category === category.id && settingsEntryAllowed(entry, can, access)),
  })).filter(category => category.entries.length > 0);
}

export function settingsCategoryHref(companyId: string, categoryId: SettingsCategoryId) {
  return `/companies/${companyId}/settings/categories/${categoryId}`;
}

export function activeSettingsCategory(companyId: string, pathname: string, categories: ReturnType<typeof visibleSettingsCategories>) {
  return categories.find(category => pathname === settingsCategoryHref(companyId, category.id) ||
    category.entries.some(entry => {
      const href = settingsHref(companyId, entry);
      return pathname === href || pathname.startsWith(`${href}/`);
    }));
}
