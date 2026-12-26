'use client';

import { ChatRoundDotsIcon as ChatCircleDotsIcon } from '@solar-icons/react/bold-duotone/chat-round-dots';
import { CopyIcon } from '@solar-icons/react/line-duotone/copy';
import { LinkIcon } from '@solar-icons/react/linear/link';
import { useEffect, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { messengersApi, type MessengerChannel, type MessengerPairing, type PairingChallenge } from '@/lib/api/messengers';
import { formatDateTime } from '@/lib/format';
import { channelLabels } from '@/lib/report-delivery-format';

const channels: MessengerChannel[] = ['telegram', 'bale'];

export function MessengerConnectionsView() {
  const { company } = useCompany();
  const id = company.company_id;
  const toast = useToast();
  const resource = useResource(`messenger-pairings:${id}`, (signal) => messengersApi.list(id, signal));
  const available = useResource(`messenger-channels:${id}`, (signal) => messengersApi.channels(id, signal));
  const reloadPairings = resource.reload;
  const [now, setNow] = useState(() => Date.now());
  const [challenge, setChallenge] = useState<{ channel: MessengerChannel; data: PairingChallenge }>();
  const [revoking, setRevoking] = useState<MessengerPairing>();
  const [pairing, setPairing] = useState<MessengerChannel>();
  const form = useFormSubmit('messenger-connection');
  const matching = challenge ? resource.data?.find((row) => row.id === challenge.data.id) : undefined;
  const challengeActive = Boolean(challenge && !matching?.confirmed_at && !matching?.revoked_at && Date.parse(challenge.data.expires_at) > now);

  const pendingActive = resource.data?.some((row) => !row.confirmed_at && !row.revoked_at && Date.parse(row.expires_at) > now);
  useEffect(() => {
    if (!challengeActive && !pendingActive) return;
    const timer = window.setInterval(() => { setNow(Date.now()); reloadPairings(); }, 5000);
    return () => window.clearInterval(timer);
  }, [challengeActive, pendingActive, reloadPairings]);

  async function createChallenge(channel: MessengerChannel) {
    setPairing(channel);
    const result = await form.submit(() => messengersApi.challenge(id, channel));
    setPairing(undefined);
    if (result) { setChallenge({ channel, data: result }); resource.reload(); }
  }
  async function revoke() {
    if (!revoking) return;
    const result = await form.submit(async () => { await messengersApi.revoke(id, revoking.id); return true; });
    if (result) { if (challenge?.data.id === revoking.id) setChallenge(undefined); setRevoking(undefined); resource.reload(); toast.success('اتصال لغو شد.'); }
  }
  async function copy(value: string) {
    try { await navigator.clipboard.writeText(value); toast.success('کپی شد.'); }
    catch { toast.error('کپی خودکار ممکن نیست. متن را انتخاب کنید.'); }
  }

  return <>
    <PageHeader icon={<LinkIcon size={24} />} title="اتصالات پیام‌رسان" actions={<Button variant="secondary" busy={resource.loading} onClick={() => { setNow(Date.now()); resource.reload(); available.reload(); }}>به‌روزرسانی وضعیت</Button>} />
    {(resource.loading && !resource.data) || (available.loading && !available.data) ? <Panel><SkeletonRows /></Panel> : resource.error || available.error ? <Panel><ErrorState message={errorMessage(resource.error ?? available.error)} action={<Button onClick={() => { resource.reload(); available.reload(); }}>تلاش مجدد</Button>} /></Panel> : <div className="grid gap-4 lg:grid-cols-2">
      {channels.map((channel) => {
        const configured = available.data?.includes(channel) ?? false;
        const rows = resource.data?.filter((row) => row.channel === channel) ?? [];
        const active = rows.find((row) => row.confirmed_at && !row.revoked_at);
        const pending = rows.find((row) => !row.confirmed_at && !row.revoked_at && Date.parse(row.expires_at) > now);
        const local = challenge?.channel === channel ? challenge.data : undefined;
        const localRow = local ? rows.find((row) => row.id === local.id) : undefined;
        const showCode = local && !localRow?.confirmed_at && !localRow?.revoked_at && Date.parse(local.expires_at) > now;
        return <Panel key={channel} aria-label={`اتصال ${channelLabels[channel]}`} className="space-y-4">
          <div className="flex items-center justify-between gap-3"><h2 className="flex items-center gap-2 text-base font-medium"><ChatCircleDotsIcon aria-hidden size={22} className="text-primary" />{channelLabels[channel]}</h2>
            <Badge tone={!configured ? 'neutral' : active ? 'success' : pending || showCode ? 'warning' : 'neutral'}>{!configured ? 'در دسترس نیست' : active ? 'متصل' : pending || showCode ? 'در انتظار تأیید' : 'متصل‌نشده'}</Badge>
          </div>
          {active ? <div className="flex flex-wrap items-center justify-between gap-2 rounded-panel border border-border bg-surface p-3"><p className="text-sm">اتصال شخصی · {formatDateTime(active.confirmed_at!)}</p><Button variant="destructive" disabled={form.busy} onClick={() => { form.clearErrors(); setRevoking(active); }}>قطع اتصال</Button></div> : null}
          {configured && showCode ? <div className="space-y-3 rounded-panel border border-border bg-surface p-3">
            <p className="text-sm">کد یک‌بارمصرف را در گفت‌وگوی خصوصی ربات پیکربندی‌شدهٔ سازمان برای همین شرکت استفاده کنید.</p>
            <TextField id={`messenger-${channel}-token`} label="کد یک‌بارمصرف اتصال" value={local.token} ltr readOnly />
            <Button icon={<CopyIcon size={18} />} variant="secondary" onClick={() => copy(local.token)}>کپی کد اتصال</Button>
            <TextField id={`messenger-${channel}-company`} label="شناسهٔ شرکت" value={id} ltr readOnly />
            <Button icon={<CopyIcon size={18} />} variant="secondary" onClick={() => copy(id)}>کپی شناسهٔ شرکت</Button>
            <p className="text-sm text-muted">اعتبار کد تا {formatDateTime(local.expires_at)}</p>
            <div className="flex flex-wrap gap-2"><Button variant="secondary" onClick={resource.reload}>بررسی تأیید اتصال</Button>{pending?.id === local.id ? <Button variant="destructive" onClick={() => { form.clearErrors(); setRevoking(pending); }}>لغو کد</Button> : null}</div>
          </div> : configured && pending ? <FormMessage tone="warning">درخواست اتصال تا {formatDateTime(pending.expires_at)} معتبر است. برای دریافت کد تازه، درخواست جدید ایجاد کنید.</FormMessage> : null}
          {configured && <Button className="w-full" disabled={form.busy} busy={pairing === channel} onClick={() => createChallenge(channel)}>{active ? 'ایجاد اتصال جایگزین' : pending || showCode ? 'دریافت کد جدید' : 'دریافت کد اتصال'}</Button>}
          {pending && (!configured || !showCode) ? <Button className="w-full" variant="secondary" onClick={() => { form.clearErrors(); setRevoking(pending); }}>لغو درخواست اتصال</Button> : null}
        </Panel>;
      })}
    </div>}
    {!revoking ? <FormMessage>{form.formError}</FormMessage> : null}
    <DialogPresence>{revoking ? <Dialog open title={revoking.confirmed_at ? `قطع اتصال ${channelLabels[revoking.channel]}` : 'لغو کد اتصال'} onClose={() => { if (!form.busy) setRevoking(undefined); }} footer={<Button variant="destructive" className="w-full" busy={form.busy} onClick={revoke}>تأیید قطع اتصال</Button>}><div className="space-y-3"><p>{revoking.confirmed_at ? 'اتصال شخصی به این شرکت قطع می‌شود و درخواست‌های بعدی پیام‌رسان نیازمند اتصال دوباره خواهند بود.' : 'کد یک‌بارمصرف فعلی دیگر قابل استفاده نخواهد بود.'}</p><FormMessage>{form.formError}</FormMessage></div></Dialog> : null}</DialogPresence>
  </>;
}
