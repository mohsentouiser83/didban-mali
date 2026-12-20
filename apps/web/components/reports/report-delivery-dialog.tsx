import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { reportDeliveryApi, type Delivery, type DeliverySchedule, type DeliveryChannel, type DeliveryIntent, type DeliveryRecipient } from '@/lib/api/report-delivery';
import type { StudioSaved } from '@/lib/api/report-studio';
import { formatDateTime, toPersianDigits } from '@/lib/format';
import { journalDateToIso, latinDigits } from '@/lib/journal-format';
import { channelLabels, recipientLabel, tehranScheduleIso } from '@/lib/report-delivery-format';

type DeliveryMode = 'now' | 'scheduled' | 'recurring';
type Review = { intent: DeliveryIntent; interval: number | null; recipient: DeliveryRecipient };

export function ReportDeliveryDialog({ companyId, saved, recipients, canSchedule, initialRecurring = false, onClose, onCreated }: {
  companyId: string; saved: StudioSaved; recipients: DeliveryRecipient[]; canSchedule: boolean; initialRecurring?: boolean;
  onClose: () => void; onCreated: (scheduled: boolean) => void;
}) {
  const [recipientId, setRecipientId] = useState('');
  const [channel, setChannel] = useState<DeliveryChannel>('email');
  const [mode, setMode] = useState<DeliveryMode>(initialRecurring && canSchedule ? 'recurring' : 'now');
  const [date, setDate] = useState('');
  const [time, setTime] = useState('09:00');
  const [interval, setInterval] = useState('7');
  const [requestKey] = useState(() => crypto.randomUUID());
  const [review, setReview] = useState<Review>();
  const form = useFormSubmit('delivery', { recipient_membership_id: 'recipient', scheduled_for: 'date', first_run_at: 'date', interval_days: 'interval' });
  const recipient = recipients.find((item) => item.membership_id === recipientId);

  function prepareReview() {
    if (!recipient) return form.reject({ recipient: 'گیرندهٔ مجاز را انتخاب کنید.' });
    if (!recipient.channels.includes(channel)) return form.reject({ channel: 'کانال متصل گیرنده را انتخاب کنید.' });
    let scheduledFor: string | null = null;
    if (mode !== 'now') {
      if (!journalDateToIso(date)) return form.reject({ date: 'تاریخ شمسی معتبر را وارد کنید.' });
      scheduledFor = tehranScheduleIso(date, time);
      if (!scheduledFor) return form.reject({ time: 'زمان معتبر تهران را وارد کنید.' });
      if (Date.parse(scheduledFor) <= Date.now()) return form.reject({ date: 'زمان ارسال باید در آینده باشد.' });
    }
    const days = mode === 'recurring' ? Number(latinDigits(interval)) : null;
    if (mode === 'recurring' && (!Number.isInteger(days) || days! < 1 || days! > 365)) return form.reject({ interval: 'فاصلهٔ اجرا باید بین ۱ تا ۳۶۵ روز باشد.' });
    form.clearErrors();
    setReview({ intent: { recipient_membership_id: recipient.membership_id, channel, request_key: requestKey, scheduled_for: scheduledFor }, interval: days, recipient });
    requestAnimationFrame(() => document.getElementById('delivery-confirm')?.focus());
  }
  async function confirm() {
    if (!review) return;
    const result = await form.submit<Delivery | DeliverySchedule>(() => review.interval !== null ? reportDeliveryApi.createSchedule(companyId, saved, review.intent, review.interval) : reportDeliveryApi.create(companyId, saved, review.intent));
    if (result) onCreated(review.interval !== null);
  }
  return <Dialog open title={review ? 'بررسی و تأیید تحویل' : 'ارسال گزارش'} onClose={() => { if (!form.busy) onClose(); }} footer={review ? <div className="grid w-full gap-2 sm:grid-cols-2">
    <Button variant="secondary" disabled={form.busy} onClick={() => { setReview(undefined); form.clearErrors(); }}>بازگشت به تنظیمات</Button>
    <Button id="delivery-confirm" busy={form.busy} onClick={confirm}>{review.interval !== null ? 'تأیید برنامهٔ تکرارشونده' : 'تأیید درخواست ارسال'}</Button>
  </div> : <Button className="w-full" onClick={prepareReview} disabled={!recipients.length}>بررسی درخواست</Button>}>
    <div className="grid gap-3">
      <div className="rounded-panel bg-canvas p-3 space-y-1">
        <p className="font-medium wrap-anywhere">{saved.definition.title}</p>
        <div className="flex flex-wrap gap-2"><Badge>نسخهٔ {toPersianDigits(String(saved.version))}</Badge><Badge tone={saved.approved_by ? 'success' : 'warning'}>{saved.approved_by ? 'تأییدشده' : 'تأییدنشده'}</Badge></div>
      </div>
      {review ? <>
        <dl className="grid gap-3 text-sm">
          <div><dt className="text-muted">گیرنده</dt><dd className="font-medium">{recipientLabel(review.recipient)}{review.recipient.email && review.intent.channel === 'email' ? <bdi className="block text-xs text-muted">{review.recipient.email}</bdi> : null}</dd></div>
          <div><dt className="text-muted">کانال</dt><dd>{channelLabels[review.intent.channel]}</dd></div>
          <div><dt className="text-muted">زمان اجرا</dt><dd>{review.intent.scheduled_for ? formatDateTime(review.intent.scheduled_for) : 'پس از ثبت درخواست'}</dd></div>
          {review.interval !== null ? <div><dt className="text-muted">تکرار</dt><dd>هر {toPersianDigits(String(review.interval))} روز، همان نسخهٔ ثابت</dd></div> : null}
          <div><dt className="text-muted">اثر انگشت نسخه</dt><dd className="text-xs wrap-anywhere"><bdi>{saved.digest}</bdi></dd></div>
        </dl>
        <p className="text-sm text-muted">پیوند محافظت‌شدهٔ همین نسخه برای گیرنده ارسال می‌شود. دسترسی گیرنده هنگام اجرا دوباره بررسی می‌شود.</p>
      </> : <>
        {!recipients.length ? <FormMessage tone="warning">گیرنده‌ای با دسترسی به این نسخه وجود ندارد.</FormMessage> : null}
        <SelectField id="delivery-recipient" label="گیرنده" required data-initial-focus value={recipientId} placeholder="انتخاب گیرنده" error={form.fieldErrors.recipient} options={recipients.map((item) => ({ value: item.membership_id, label: `${recipientLabel(item)}${item.email ? ` · ${item.email}` : ''}` }))} onChange={(event) => { setRecipientId(event.target.value); setChannel('email'); }} />
        <SelectField id="delivery-channel" label="کانال" required value={channel} disabled={!recipient} error={form.fieldErrors.channel} options={(recipient?.channels ?? ['email'] as DeliveryChannel[]).map((value) => ({ value, label: channelLabels[value] }))} onChange={(event) => setChannel(event.target.value as DeliveryChannel)} />
        {recipient && recipient.channels.length < 3 ? <p className="text-sm text-muted">کانال‌های پیام‌رسان متصل به گیرنده در فهرست نمایش داده می‌شوند. <ButtonLink variant="ghost" href={`/companies/${companyId}/settings/connections`}>مدیریت اتصال شخصی</ButtonLink></p> : null}
        <SelectField id="delivery-mode" label="زمان تحویل" value={mode} options={[{ value: 'now', label: 'اکنون' }, { value: 'scheduled', label: 'زمان مشخص' }, ...(canSchedule ? [{ value: 'recurring', label: 'تکرارشونده' }] : [])]} onChange={(event) => setMode(event.target.value as DeliveryMode)} />
        {mode !== 'now' ? <div className="grid gap-3 sm:grid-cols-2">
          <TextField id="delivery-date" label="تاریخ اجرا (شمسی)" calendar ltr required value={date} placeholder="۱۴۰۵/۱۰/۰۱" error={form.fieldErrors.date} onChange={(event) => setDate(event.target.value)} />
          <TextField id="delivery-time" label="ساعت تهران" ltr required value={time} placeholder="09:00" error={form.fieldErrors.time} onChange={(event) => setTime(event.target.value)} />
        </div> : null}
        {mode === 'recurring' ? <TextField id="delivery-interval" label="فاصلهٔ تکرار (روز)" required inputMode="numeric" value={interval} error={form.fieldErrors.interval} onChange={(event) => setInterval(event.target.value)} hint="هر اجرا همین نسخهٔ ثابت را ارسال می‌کند." /> : null}
      </>}
      <FormMessage>{form.formError}</FormMessage>
    </div>
  </Dialog>;
}
