import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { Plane2Icon as PaperPlaneTiltIcon } from '@solar-icons/react/line-duotone/plane-2';
import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { detailIcon } from '@/components/ui/detail';
import { Dialog } from '@/components/ui/dialog';
import { DetailField, FormMessage } from '@/components/ui/field';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { reportDeliveryApi, type Delivery, type DeliveryRecipient, type DeliverySchedule } from '@/lib/api/report-delivery';
import { formatDateTime, toPersianDigits } from '@/lib/format';
import { canRetryDelivery, canRevokeDelivery, channelLabels, deliveryReason, deliveryStatus, deliveryStatusLabels, recipientLabel } from '@/lib/report-delivery-format';

export function DeliveryState({ delivery }: { delivery: Delivery }) {
  const state = deliveryStatus(delivery);
  return <div className="space-y-1"><Badge tone={state.tone}>{state.label}</Badge>{delivery.provider_reason && !delivery.revoked ? <p className="max-w-xs text-sm text-muted">{deliveryReason(delivery.provider_reason)}</p> : null}</div>;
}

export function DeliveryHistory({ rows, onAction, onDetail, reload }: { reload: () => void; rows: Delivery[]; onDetail: (item: Delivery) => void; onAction: (item: Delivery, action: 'retry' | 'revoke') => void }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const allowed = can('report_deliveries', 'export');
  return <Table onBatchComplete={reload} emptyContent={<EmptyState icon={<PaperPlaneTiltIcon size={40} />} title="درخواستی برای این نسخه ثبت نشده است" />} stickyFirstColumn caption="تاریخچهٔ تحویل این نسخه"><THead><tr><TH>گیرنده</TH><TH>کانال</TH><TH>زمان برنامه‌ریزی‌شده</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>
    {rows.map((row) => <TR key={row.id} detail={() => onDetail(row)} batch={{
      label: `${row.recipient_name ?? 'گیرنده'}، ${channelLabels[row.channel]}، ${formatDateTime(row.scheduled_for)}`,
      version: row.provider_version,
      actions: [
        ...(allowed && canRetryDelivery(row) ? [{
          id: 'retry', label: 'تلاش مجدد برای ارسال', description: 'همان درخواست‌ها و نسخه‌ها دوباره در صف اجرا قرار می‌گیرند.',
          run: () => reportDeliveryApi.retry(id, row),
        }] : []),
        ...(allowed && canRevokeDelivery(row) ? [{
          id: 'revoke', label: 'لغو ارسال', destructive: true, description: 'درخواست‌هایی که ارسالشان آغاز نشده است لغو می‌شوند.',
          run: () => reportDeliveryApi.revoke(id, row),
        }] : []),
      ],
    }}><TD className="min-w-32">{row.recipient_name ?? 'گیرندهٔ خارج از دسترس'}</TD><TD>{channelLabels[row.channel]}</TD><TD className="whitespace-nowrap"><time dateTime={row.scheduled_for}>{formatDateTime(row.scheduled_for)}</time></TD><TD><DeliveryState delivery={row} /></TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.recipient_name??'گیرنده'}، ${formatDateTime(row.scheduled_for)}`} actions={[...(canRetryDelivery(row) ? [{ id: 'retry', label: "تلاش مجدد", onSelect: () => onAction(row, 'retry') }] : []), ...(canRevokeDelivery(row) ? [{ id: 'revoke', label: "لغو ارسال", onSelect: () => onAction(row, 'revoke'), destructive: true }] : []), { id: 'details', label: "جزئیات", onSelect: () => onDetail(row) }]}/></TD></TR>)}
  </tbody></Table>;
}

export function DeliverySchedules({ rows, recipients, canCancel, onCancel, onHistory, reload }: {
  reload: () => void;
  rows: DeliverySchedule[]; recipients: DeliveryRecipient[]; canCancel: boolean; onCancel: (item: DeliverySchedule) => void; onHistory: (item: DeliverySchedule) => void;
}) {
  const { company } = useCompany();
  return <Table onBatchComplete={reload} emptyContent={<EmptyState icon={<CalendarBlankIcon size={40} />} title="برنامهٔ تکرار‌شونده‌ای ثبت نشده است" />} stickyFirstColumn caption="برنامه‌های تکرار‌شوندهٔ همین نسخه"><THead><tr><TH>گیرنده</TH><TH>کانال</TH><TH>شروع</TH><TH>تکرار</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>
    {rows.map((row) => { const recipient = recipients.find((item) => item.membership_id === row.action.recipient_membership_id); return <TR key={row.id} detail={() => onHistory(row)} batch={row.enabled && canCancel ? {
      label: `${recipient ? recipientLabel(recipient) : 'گیرنده'}، ${channelLabels[row.action.channel]}، ${formatDateTime(row.first_run_at)}`,
      version: row.version,
      actions: [{
        id: 'stop', label: 'توقف برنامهٔ ارسال', description: 'اجراهای آیندهٔ این برنامه‌ها متوقف می‌شوند.',
        destructive: true, run: () => reportDeliveryApi.cancelSchedule(company.company_id, row),
      }],
    } : undefined}>
      <TD className="min-w-32">{recipient ? recipientLabel(recipient) : 'گیرندهٔ خارج از دسترس'}</TD><TD>{channelLabels[row.action.channel]}</TD><TD className="whitespace-nowrap">{formatDateTime(row.first_run_at)}</TD><TD className="whitespace-nowrap">{row.interval_days ? `هر ${toPersianDigits(String(row.interval_days))} روز` : 'یک بار'}</TD><TD><Badge tone={row.enabled ? 'success' : 'neutral'}>{row.enabled ? 'فعال' : 'متوقف‌شده'}</Badge></TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${recipient?recipientLabel(recipient):'گیرنده'}، ${formatDateTime(row.first_run_at)}`} actions={[{ id: 'history', label: "تاریخچهٔ اجرا", onSelect: () => onHistory(row) }, ...(row.enabled && canCancel ? [{ id: 'stop', label: "توقف برنامه", onSelect: () => onCancel(row), destructive: true }] : [])]}/></TD>
    </TR>; })}
  </tbody></Table>;
}

export function DeliveryActionDialog({ companyId, item, action, onClose, onDone }: {
  companyId: string; item: Delivery; action: 'retry' | 'revoke'; onClose: () => void; onDone: () => void;
}) {
  const form = useFormSubmit('delivery-action');
  async function submit() { const result = await form.submit(() => action === 'retry' ? reportDeliveryApi.retry(companyId, item) : reportDeliveryApi.revoke(companyId, item)); if (result) onDone(); }
  return <Dialog open title={action === 'retry' ? 'تلاش مجدد برای ارسال' : 'لغو درخواست ارسال'} onClose={() => { if (!form.busy) onClose(); }} footer={<Button className="w-full" variant={action === 'revoke' ? 'destructive' : 'primary'} busy={form.busy} onClick={submit}>{action === 'retry' ? 'تأیید تلاش مجدد' : 'تأیید لغو ارسال'}</Button>}>
    <div className="space-y-3"><p>گیرندهٔ {item.recipient_name ?? 'ثبت‌شده'} · {channelLabels[item.channel]} · نسخهٔ {toPersianDigits(String(item.report_version))}</p><DeliveryState delivery={item} />
      <p className="text-sm text-muted">{action === 'retry' ? 'همان درخواست و نسخه دوباره در صف اجرا قرار می‌گیرند.' : 'درخواست در صورت شروع‌نشدن ارسال توسط سرویس لغو می‌شود.'}</p><FormMessage>{form.formError}</FormMessage></div>
  </Dialog>;
}

export function ScheduleCancelDialog({ companyId, item, onClose, onDone }: { companyId: string; item: DeliverySchedule; onClose: () => void; onDone: () => void }) {
  const form = useFormSubmit('delivery-cancel-schedule');
  async function cancel() { const result = await form.submit(() => reportDeliveryApi.cancelSchedule(companyId, item)); if (result) onDone(); }
  return <Dialog open title="توقف برنامهٔ ارسال" onClose={() => { if (!form.busy) onClose(); }} footer={<Button className="w-full" variant="destructive" busy={form.busy} onClick={cancel}>تأیید توقف برنامه</Button>}>
    <div className="space-y-3"><p>اجرا‌های آیندهٔ برنامهٔ نسخهٔ {toPersianDigits(String(item.action.version))} متوقف می‌شوند. درخواست‌های تحویلی که قبلاً ثبت شده‌اند در تاریخچه قابل پیگیری و در صورت امکان قابل لغو هستند.</p><FormMessage>{form.formError}</FormMessage></div>
  </Dialog>;
}

export function ScheduleHistoryDialog({ companyId, item, onClose }: { companyId: string; item: DeliverySchedule; onClose: () => void }) {
  const [deliveryId, setDeliveryId] = useState<string>();
  const history = useResource(`delivery-schedule-runs:${companyId}:${item.id}`, (signal) => reportDeliveryApi.scheduleHistory(companyId, item.id, signal));
  const selected = useResource(deliveryId ? `delivery-run:${companyId}:${deliveryId}` : null, (signal) => reportDeliveryApi.get(companyId, deliveryId!, signal));
  return <Dialog open title="تاریخچهٔ اجرای برنامه" size="lg" onClose={onClose}>
    <div className="space-y-3"><div className="flex items-center justify-between gap-2"><Badge>نسخهٔ {toPersianDigits(String(item.action.version))}</Badge><Button icon={detailIcon('refresh')} variant="soft" onClick={history.reload}>به‌روزرسانی</Button></div>
      {history.loading ? <SkeletonRows /> : history.error ? <ErrorState message={errorMessage(history.error)} action={<Button onClick={history.reload}>تلاش مجدد</Button>} /> : <Table stickyFirstColumn caption="اجرا‌های زمان‌بندی‌شده" emptyContent={<EmptyState icon={<CalendarBlankIcon size={40} />} title="برنامه هنوز اجرا نشده است" />}><THead><tr><TH>زمان اجرا</TH><TH>نتیجه</TH><TH className="w-px"><span className="sr-only">تحویل</span></TH></tr></THead><tbody>
        {history.data?.length ? history.data.map((run) => <TR key={`${run.version}:${run.due_at}`} detail={run.record_id ? () => setDeliveryId(run.record_id!) : undefined}><TD className="whitespace-nowrap">{formatDateTime(run.due_at)}</TD><TD><Badge tone={run.status === 'succeeded' ? 'success' : 'warning'}>{run.outcome === 'delivery_queued' ? 'درخواست ثبت شد' : run.status === 'blocked' ? 'اجرا مسدود شد' : 'اجرا ثبت شد'}</Badge></TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${formatDateTime(run.due_at)}`} actions={[...(run.record_id ? [{ id: 'view', label: "مشاهدهٔ تحویل", onSelect: () => setDeliveryId(run.record_id!) }] : [])]}/></TD></TR>) : null}
      </tbody></Table>}
      {deliveryId ? <div className="rounded-panel border border-border bg-surface p-3 space-y-2"><div className="flex justify-between gap-2"><h3 className="font-medium">وضعیت درخواست تحویل</h3><Button variant="ghost" onClick={() => setDeliveryId(undefined)}>بستن</Button></div>{selected.loading ? <SkeletonRows rows={2} /> : selected.error ? <ErrorState message={errorMessage(selected.error)} /> : selected.data ? <><p className="text-sm">{selected.data.recipient_name ?? 'گیرندهٔ ثبت‌شده'} · {channelLabels[selected.data.channel]}</p><DeliveryState delivery={selected.data} /></> : null}</div> : null}
    </div>
  </Dialog>;
}

export function DeliveryDetailsDialog({ companyId, item, onClose }: { companyId: string; item: Delivery; onClose: () => void }) {
  const resource = useResource(`delivery-events:${companyId}:${item.id}`, (signal) => reportDeliveryApi.events(companyId, item.id, signal));
  const current = useResource(`delivery-detail:${companyId}:${item.id}`, (signal) => reportDeliveryApi.get(companyId, item.id, signal));
  const latest = current.data ?? item;
  return <Dialog open title="جزئیات تحویل گزارش" size="lg" onClose={onClose}>
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2"><DeliveryState delivery={latest} /><Button icon={detailIcon('refresh')} variant="soft" onClick={() => { resource.reload(); current.reload(); }}>به‌روزرسانی</Button></div>
      <dl className="grid gap-2 text-sm sm:grid-cols-2"><DetailField label="گیرنده" icon={detailIcon('person')}>{latest.recipient_name ?? 'گیرندهٔ ثبت‌شده'}</DetailField><DetailField label="کانال" icon={detailIcon('channel')}>{channelLabels[latest.channel]}</DetailField><DetailField label="زمان ثبت درخواست" icon={detailIcon('time')}>{formatDateTime(latest.created_at)}</DetailField><DetailField label="زمان برنامه‌ریزی‌شده" icon={detailIcon('schedule')}>{formatDateTime(latest.scheduled_for)}</DetailField>{latest.revoked_at ? <DetailField label="زمان لغو" icon={detailIcon('cancel')}>{formatDateTime(latest.revoked_at)}</DetailField> : null}</dl>
      {current.error ? <FormMessage>{errorMessage(current.error)}</FormMessage> : null}
      {resource.loading ? <SkeletonRows /> : resource.error ? <ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>} /> : <Table stickyFirstColumn caption="رویداد‌های تحویل"><THead><tr><TH>نسخهٔ وضعیت</TH><TH>زمان</TH><TH>وضعیت سرویس</TH></tr></THead><tbody>{resource.data?.map((event) => <TR key={event.version}><TD>{toPersianDigits(String(event.version))}</TD><TD className="whitespace-nowrap">{formatDateTime(event.created_at)}</TD><TD><Badge tone={deliveryStatusLabels[event.status]?.tone ?? 'neutral'}>{deliveryStatusLabels[event.status]?.label ?? 'نامشخص'}</Badge>{event.reason ? <p className="text-sm text-muted">{deliveryReason(event.reason)}</p> : null}</TD></TR>)}</tbody></Table>}
    </div>
  </Dialog>;
}
