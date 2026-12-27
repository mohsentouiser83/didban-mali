'use client';
import { DetailField } from '@/components/ui/field';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { TabContent } from '@/components/ui/section-tabs';

import { ViewTabs } from '@/components/ui/selection';
import { Plane2Icon as PaperPlaneTiltIcon } from '@solar-icons/react/line-duotone/plane-2';
import { useEffect, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { reportDeliveryApi, type Delivery, type DeliverySchedule } from '@/lib/api/report-delivery';
import { studioApi, type StudioSaved } from '@/lib/api/report-studio';
import { formatDate, toPersianDigits } from '@/lib/format';
import { ReportDeliveryDialog, type DeliveryMode } from './report-delivery-dialog';
import { DeliveryActionDialog, DeliveryDetailsDialog, DeliveryHistory, DeliverySchedules, ScheduleCancelDialog, ScheduleHistoryDialog } from './report-delivery-history';
import { DialogPresence } from '@/components/ui/dialog';

const PAGE_SIZE = 50;

export function ReportDeliveryView({ reportId, version }: { reportId: string; version: number }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const record = useResource(`delivery-report:${id}:${reportId}:${version}`, (signal) => studioApi.read(id, reportId, version, signal));
  const saved = record.data;
  const hasPayroll = saved?.definition.source === 'payroll' || saved?.definition.widgets.some((widget) => widget.source === 'payroll');
  const allowed = !hasPayroll || can('payroll', 'export');
  return <>
    <PageHeader icon={<PaperPlaneTiltIcon size={24} />} title="ارسال و زمان‌بندی گزارش" />
    {record.loading ? <Panel><SkeletonRows /></Panel> : record.error ? <Panel><ErrorState message={errorMessage(record.error)} action={<Button onClick={record.reload}>تلاش مجدد</Button>} /></Panel> : saved && allowed ? <ReportDeliveryWorkspace saved={saved} /> : <Panel><ErrorState message="مجوز تحویل این نسخه در دسترس نیست." /></Panel>}
  </>;
}

function ReportDeliveryWorkspace({ saved }: { saved: StudioSaved }) {
  const { company, can } = useCompany();
  const toast = useToast();
  const id = company.company_id;
  const [view, setView] = useState<'history' | 'schedules'>('history');
  const [page, setPage] = useState(0);
  const [creating, setCreating] = useState<DeliveryMode|null>(null);
  const [action, setAction] = useState<{ item: Delivery; kind: 'retry' | 'revoke' }>();
  const [detail, setDetail] = useState<Delivery>();
  const [cancel, setCancel] = useState<DeliverySchedule>();
  const [scheduleHistory, setScheduleHistory] = useState<DeliverySchedule>();
  const recipients = useResource(`report-recipients:${id}:${saved.id}:${saved.version}`, (signal) => reportDeliveryApi.recipients(id, saved, signal));
  const history = useResource(view === 'history' ? `report-deliveries:${id}:${saved.id}:${saved.version}:${page}` : null, (signal) => reportDeliveryApi.list(id, saved, page * PAGE_SIZE, PAGE_SIZE + 1, signal));
  const schedules = useResource(view === 'schedules' ? `report-schedules:${id}:${saved.id}:${saved.version}` : null, (signal) => reportDeliveryApi.schedules(id, saved, signal));
  const active = view === 'history' ? history : schedules;
  const historyData = history.data;
  const reloadHistory = history.reload;
  const pending = view === 'history' && historyData?.some((item) => !item.revoked && (item.retry_pending || item.status === 'in_flight' || item.status === 'queued'));
  useEffect(() => {
    if (!pending) return;
    const timer = window.setInterval(() => {
      if (historyData?.some((item) => !item.revoked && (item.retry_pending || item.status === 'in_flight' || item.status === 'queued' && Date.parse(item.scheduled_for) <= Date.now()))) reloadHistory();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [pending, historyData, reloadHistory]);
  function refresh() { active.reload(); recipients.reload(); }
  function created(recurring: boolean) {
    setCreating(null); setPage(0); setView(recurring ? 'schedules' : 'history');
    history.reload(); schedules.reload();
    toast.success(recurring ? 'برنامهٔ ارسال ثبت شد.' : 'درخواست ارسال در صف ثبت شد.');
  }
  return <>
    <Panel className="space-y-3" aria-label="نسخهٔ مورد تحویل">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-2"><h2 className="text-xl font-medium wrap-anywhere">{saved.definition.title}</h2>
          <div className="flex flex-wrap gap-2"><Badge>نسخهٔ {toPersianDigits(String(saved.version))}</Badge><Badge tone={saved.approved_by ? 'success' : 'warning'}>{saved.approved_by ? 'تأیید‌شده' : 'تأیید‌نشده'}</Badge><Badge>نسخهٔ ثابت</Badge></div>
        </div>

      </div>
      <dl className="grid gap-3 sm:grid-cols-2">
        <DetailField label="دورهٔ گزارش" icon={detailIcon('period')}>{formatDate(saved.report.basis.start_date)} تا {formatDate(saved.report.basis.end_date)}</DetailField>
        <DetailField label="اثر انگشت نسخه" icon={detailIcon('fingerprint')}><bdi className="break-all font-mono text-xs">{saved.digest}</bdi></DetailField>
      </dl>
      <DetailActions><Button icon={detailIcon('source')} disabled={recipients.loading||Boolean(recipients.error)} onClick={()=>setCreating("now")}>ارسال فوری</Button><Button icon={detailIcon('schedule')} variant="soft" disabled={recipients.loading||Boolean(recipients.error)} onClick={()=>setCreating("scheduled")}>زمان‌بندی ارسال</Button>{can("reports","create")&&<Button icon={detailIcon('automation')} variant="soft" disabled={recipients.loading||Boolean(recipients.error)} onClick={()=>setCreating("recurring")}>ارسال تکرارشونده</Button>}<ButtonLink variant="ghost" icon={detailIcon('link')} href={`/companies/${id}/reports/studio?report=${encodeURIComponent(saved.id)}&version=${saved.version}`}>مشاهدهٔ نسخهٔ گزارش</ButtonLink></DetailActions>
      {recipients.error ? <ErrorState message={errorMessage(recipients.error)} action={<Button variant="secondary" onClick={recipients.reload}>تلاش مجدد</Button>} /> : null}
    </Panel>
    <Panel className="space-y-4" aria-label="تاریخچه و برنامه‌های تحویل">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ViewTabs label="نمای تحویل گزارش" value={view} options={[{value:'history',label:'تاریخچهٔ تحویل'},{value:'schedules',label:'برنامه‌های تکرارشونده'}]} onChange={setView}/>
        <Button variant="secondary" busy={active.loading} onClick={refresh}>به‌روزرسانی</Button>
      </div>
      <TabContent value={view} className="space-y-4">{active.loading && !active.data ? <SkeletonRows rows={4} /> : active.error ? <ErrorState message={errorMessage(active.error)} action={<Button variant="secondary" onClick={active.reload}>تلاش مجدد</Button>} /> : view === 'history' ? <>
        <DeliveryHistory reload={history.reload} rows={history.data?.slice(0, PAGE_SIZE) ?? []} onAction={(item, kind) => setAction({ item, kind })} onDetail={setDetail} />
        {page > 0 || (history.data?.length ?? 0) > PAGE_SIZE ? <nav className="flex items-center justify-between gap-2" aria-label="صفحات تاریخچه"><Button variant="secondary" disabled={page === 0} onClick={() => setPage((value) => value - 1)}>قبلی</Button><p className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</p><Button variant="secondary" disabled={(history.data?.length ?? 0) <= PAGE_SIZE} onClick={() => setPage((value) => value + 1)}>بعدی</Button></nav> : null}
      </> : <DeliverySchedules reload={schedules.reload} rows={schedules.data ?? []} recipients={recipients.data ?? []} canCancel={can('finance_automation', 'edit')} onCancel={setCancel} onHistory={setScheduleHistory} />}</TabContent>
    </Panel>
    <DialogPresence>{creating ? <ReportDeliveryDialog companyId={id} saved={saved} recipients={recipients.data ?? []} mode={creating} onClose={() => setCreating(null)} onCreated={created} /> : null}</DialogPresence>
    <DialogPresence>{detail ? <DeliveryDetailsDialog companyId={id} item={detail} onClose={() => setDetail(undefined)} /> : null}</DialogPresence>
    <DialogPresence>{action ? <DeliveryActionDialog companyId={id} item={action.item} action={action.kind} onClose={() => setAction(undefined)} onDone={() => { toast.success(action.kind === 'retry' ? 'درخواست تلاش مجدد ثبت شد.' : 'درخواست ارسال لغو شد.'); setAction(undefined); history.reload(); }} /> : null}</DialogPresence>
    <DialogPresence>{cancel ? <ScheduleCancelDialog companyId={id} item={cancel} onClose={() => setCancel(undefined)} onDone={() => { setCancel(undefined); schedules.reload(); toast.success('برنامهٔ ارسال متوقف شد.'); }} /> : null}</DialogPresence>
    <DialogPresence>{scheduleHistory ? <ScheduleHistoryDialog companyId={id} item={scheduleHistory} onClose={() => setScheduleHistory(undefined)} /> : null}</DialogPresence>
  </>;
}
