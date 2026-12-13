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
