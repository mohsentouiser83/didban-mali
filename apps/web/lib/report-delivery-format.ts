import type { Delivery, DeliveryChannel, DeliveryRecipient, DeliveryStatus } from '@/lib/api/report-delivery';
import { roleLabels } from '@/lib/access-labels';
import { journalDateToIso, latinDigits } from '@/lib/journal-format';

export const channelLabels: Record<DeliveryChannel, string> = { email: 'ایمیل', telegram: 'تلگرام', bale: 'بله' };
export const deliveryStatusLabels: Record<DeliveryStatus, { label: string; tone: 'neutral' | 'primary' | 'success' | 'warning' | 'danger' }> = {
  queued: { label: 'در صف ارسال', tone: 'neutral' },
  in_flight: { label: 'در حال ارسال', tone: 'primary' },
  accepted: { label: 'پذیرفته‌شده توسط سرویس', tone: 'success' },
  rejected: { label: 'رد‌شده توسط سرویس', tone: 'danger' },
  retryable: { label: 'نیازمند تلاش مجدد', tone: 'warning' },
  renewal_required: { label: 'نیازمند تنظیم اتصال', tone: 'warning' },
  inquiry_required: { label: 'نتیجهٔ ارسال نامشخص', tone: 'warning' },
};
const reasons: Record<string, string> = {
  provider_unconfigured: 'سرویس ارسال در محیط اجرا تنظیم نشده است.', worker_interrupted: 'اجرای ارسال متوقف شده و نتیجه نزد سرویس نامشخص است.',
  transport_outcome_unknown: 'پاسخ قطعی از سرویس دریافت نشده است.', private_chat_required: 'ارسال پیام فقط به گفت‌وگوی خصوصی مجاز است.',
  provider_authorization_required: 'اعتبار اتصال پیام‌رسان نیاز به بررسی دارد.',
  provider_rate_limited: 'سرویس پیام‌رسان محدودیت ارسال اعمال کرده است.',
  provider_rejected: 'سرویس پیام‌رسان درخواست را رد کرده است.',
  provider_lookup_unavailable: 'پیگیری وضعیت نزد سرویس ممکن نیست.',
  smtp_temporarily_rejected: 'سرویس ایمیل درخواست را موقتاً رد کرده است.',
  smtp_rejected: 'سرویس ایمیل درخواست را رد کرده است.',
  smtp_outcome_unknown: 'نتیجهٔ پذیرش ایمیل نامشخص است.',
  smtp_authorization_or_tls_required: 'احراز هویت یا تنظیم TLS سرویس ایمیل نیاز به بررسی دارد.',
  smtp_unavailable: 'سرویس ایمیل موقتاً در دسترس نیست.',
  invalid_email_payload: 'درخواست ایمیل نامعتبر است.',
  smtp_lookup_unavailable: 'پیگیری وضعیت ایمیل در سرویس ممکن نیست.',
};
export function deliveryStatus(item: Delivery) {
  return item.revoked ? { label: 'لغو‌شده', tone: 'neutral' as const } : item.retry_pending ? { label: 'تلاش مجدد در صف', tone: 'primary' as const } : deliveryStatusLabels[item.status] ?? { label: 'وضعیت نامشخص', tone: 'warning' as const };
}
export function deliveryReason(reason: string | null) { return reason ? reasons[reason] ?? 'سرویس ارسال این وضعیت را گزارش کرده است.' : null; }
export function recipientLabel(recipient: DeliveryRecipient) { return `${recipient.display_name} · ${roleLabels[recipient.role]}`; }
export const canRetryDelivery = (row: Delivery) => !row.revoked && !row.retry_pending && (row.status === 'retryable' || row.status === 'renewal_required');
export const canRevokeDelivery = (row: Delivery) => !row.revoked && !['in_flight', 'accepted', 'inquiry_required'].includes(row.status);

const tehranOffset = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Tehran', timeZoneName: 'longOffset', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

// Convert a user-entered Jalali date and Tehran local time to an aware ISO instant.
export function tehranScheduleIso(date: string, time: string) {
  const iso = journalDateToIso(date);
  const localTime = latinDigits(time.trim());
  if (!iso || !/^([01]\d|2[0-3]):[0-5]\d$/.test(localTime)) return null;
  const probe = new Date(`${iso}T${localTime}:00Z`);
  const offset = tehranOffset.formatToParts(probe).find((part) => part.type === 'timeZoneName')?.value;
  if (!offset || !/^GMT[+-]\d{2}:\d{2}$/.test(offset)) return null;
  const result = new Date(`${iso}T${localTime}:00${offset.slice(3)}`);
  const parts = Object.fromEntries(tehranOffset.formatToParts(result).map(({ type, value }) => [type, value]));
  if (`${parts.year}-${parts.month}-${parts.day}` !== iso || `${parts.hour}:${parts.minute}` !== localTime) return null;
  return result.toISOString();
}
