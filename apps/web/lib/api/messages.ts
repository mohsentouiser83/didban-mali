// Persian copy for API errors. Known server messages map exactly; anything else
// falls back to its error code so the user never sees raw English text.

import { isApiError } from './client';

const byMessage: Record<string, string> = {
  'invalid email address': 'نشانی ایمیل معتبر نیست.',
  'installation administrator required': 'این کار فقط از مدیر نصب ساخته است.',
  'installation is already initialized': 'راهاندازی اولیه قبلاً انجام شده است.',
  'installation is not initialized': 'ابتدا راهاندازی اولیه را کامل کنید.',
  'a user with this email already exists': 'کاربری با این ایمیل وجود دارد.',
  'unsupported company profile': 'نوع فعالیت شرکت پشتیبانی نمیشود.',
  'company not found': 'شرکت پیدا نشد یا به آن دسترسی ندارید.',
  'logo must be a PNG or JPEG image': 'لوگو باید تصویر PNG یا JPEG باشد.',
  'logo exceeds 1 MB': 'حجم لوگو باید حداکثر ۱ مگابایت باشد.',
  'logo file is empty': 'فایل لوگو خالی است.',
  'company has no logo': 'لوگویی بارگذاری نشده است.',
  'user is not active': 'حساب کاربری غیرفعال است.',
  'branch code already exists': 'شعبهای با این کد وجود دارد.',
  'branch not found': 'شعبه پیدا نشد.',
  'branch was changed by someone else': 'این شعبه در این فاصله تغییر کرده است. اطلاعات تازه بارگذاری شد؛ دوباره بررسی و ذخیره کنید.',
  'member not found': 'عضو پیدا نشد.',
  'only the company owner can assign this role': 'فقط مالک شرکت یا مدیر نصب میتواند این نقش را تعیین کند.',
  'you cannot change your own access': 'دسترسی خودتان را نمیتوانید تغییر دهید.',
  'unsupported branch scope': 'دامنهٔ شعبه معتبر نیست.',
  'select at least one branch': 'دستکم یک شعبه انتخاب کنید.',
  'unknown or inactive branch': 'شعبهٔ انتخابشده وجود ندارد یا غیرفعال است.',
  'unsupported role': 'نقش انتخابشده معتبر نیست.',
  'no active user with this email': 'کاربر فعالی با این ایمیل وجود ندارد. ابتدا کاربر را بسازید.',
  'this user is already a member': 'این کاربر قبلاً عضو این شرکت است.',
  'member was changed by someone else': 'دسترسی این عضو در این فاصله تغییر کرده است. اطلاعات تازه بارگذاری شد؛ دوباره بررسی کنید.',
  'member is inactive': 'عضویت غیرفعال است. ابتدا آن را فعال کنید.',
  'you cannot grant a permission you do not hold': 'مجوزی را که خودتان ندارید نمیتوانید به دیگری بدهید.',
  'unsupported module or action': 'این مجوز در فهرست مجوزها نیست.',
  'unsupported effect': 'وضعیت مجوز معتبر نیست.',
  'email or passphrase is wrong': 'ایمیل یا عبارت عبور درست نیست.',
  'try again later': 'حساب بهدلیل تلاشهای ناموفق موقتاً قفل شده است. کمی بعد دوباره تلاش کنید.',
  'sign in required': 'نشست شما پایان یافته است. دوباره وارد شوید.',
  'request origin rejected': 'درخواست از مبدأ مجاز ارسال نشده است.',
  // Company settings (D24)
  'settings were changed by someone else': 'تنظیمات شرکت در این فاصله تغییر کرده است.',
  'fiscal year start cannot change after the first fiscal period':
    'پس از ساخت نخستین دورهٔ مالی، آغاز سال مالی تغییر نمیکند.',
  'legal name is required': 'نام را وارد کنید.',
  'national ID must be 11 digits': 'شناسهٔ ملی باید ۱۱ رقم باشد.',
  'registration number must be up to 20 digits': 'شمارهٔ ثبت باید حداکثر ۲۰ رقم باشد.',
  'national code must be 10 digits': 'کد ملی باید ۱۰ رقم باشد.',
  'economic code must be 11 to 14 digits': 'کد اقتصادی باید ۱۱ تا ۱۴ رقم باشد.',
  'postal code must be 10 digits': 'کد پستی باید ۱۰ رقم باشد.',
  'unsupported entity type': 'نوع شخص معتبر نیست.',
  'unsupported display unit': 'واحد نمایش معتبر نیست.',
  'fiscal year start month must be between 1 and 12': 'ماه آغاز سال مالی معتبر نیست.',
  'settings version not found': 'این نسخه از تنظیمات پیدا نشد.',
  'tax branch code must be up to 10 digits': 'کد شعبهٔ مالیاتی باید حداکثر ۱۰ رقم باشد.',
  'tax branch code is already used': 'این کد شعبهٔ مالیاتی برای شعبهٔ دیگری ثبت شده است.',
  'tax unit was changed by someone else': 'اطلاعات مالیاتی این شعبه در این فاصله تغییر کرده است.',
  'unknown document type': 'نوع سند شناخته نیست.',
  'prefix must start with a letter and use up to 10 Latin letters or digits':
    'پیشوند باید با حرف لاتین شروع شود و حداکثر ۱۰ حرف یا رقم لاتین داشته باشد.',
  'digits must be between 3 and 10': 'تعداد رقم باید بین ۳ تا ۱۰ باشد.',
  'prefix is already used this fiscal year': 'این پیشوند در این سال مالی برای نوع سند دیگری به کار رفته است.',
  'numbering was changed by someone else': 'شمارهگذاری در این فاصله تغییر کرده است.',
  'numbering already issued for this fiscal year':
    'در این سال مالی شماره صادر شده است؛ تنظیمات شمارهگذاری این سال دیگر تغییر نمیکند.',
  'title must be 1 to 120 characters': 'عنوان باید ۱ تا ۱۲۰ نویسه باشد.',
  'template was changed by someone else': 'این قالب در این فاصله تغییر کرده است.',
};

const byCode: Record<string, string> = {
  network: 'ارتباط با سرور برقرار نشد. اتصال را بررسی و دوباره تلاش کنید.',
  unauthenticated: 'نشست شما پایان یافته است. دوباره وارد شوید.',
  forbidden: 'مجوز این کار را ندارید.',
  not_found: 'مورد درخواستشده پیدا نشد.',
  conflict: 'این اطلاعات در این فاصله تغییر کرده است. دوباره بررسی کنید.',
  invalid_input: 'مقدار واردشده معتبر نیست.',
  cross_site_request: 'درخواست از مبدأ مجاز ارسال نشده است.',
  invalid_credentials: 'ایمیل یا عبارت عبور درست نیست.',
  too_many_attempts: 'حساب بهدلیل تلاشهای ناموفق موقتاً قفل شده است. کمی بعد دوباره تلاش کنید.',
};

// Messages that start with a known prefix and carry detail (e.g. passphrase rules).
const byPrefix: [string, string][] = [
  ['missing permission', 'مجوز این کار را ندارید.'],
  ['passphrase must be', 'عبارت عبور باید بین ۱۲ تا ۲۵۶ نویسه باشد.'],
  ['address must be at most', 'نشانی باید حداکثر ۵۰۰ نویسه باشد.'],
  ['phone must be at most', 'تلفن باید حداکثر ۳۰ نویسه باشد.'],
  ['letterhead_footer must be at most', 'پاورقی باید حداکثر ۵۰۰ نویسه باشد.'],
  ['legal_name must be at most', 'نام باید حداکثر ۲۰۰ نویسه باشد.'],
];

export function errorMessage(error: unknown): string {
  if (!isApiError(error)) return 'خطای پیشبینینشدهای رخ داد. دوباره تلاش کنید.';
  const exact = byMessage[error.message];
  if (exact) return exact;
  const prefixed = byPrefix.find(([prefix]) => error.message.startsWith(prefix));
  if (prefixed) return prefixed[1];
  return byCode[error.code] ?? 'خطای پیشبینینشدهای رخ داد. دوباره تلاش کنید.';
}

// The field an error belongs to, if the server identified one.
export function errorField(error: unknown): string | null {
  return isApiError(error) ? error.field : null;
}
