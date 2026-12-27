'use client';
import { DetailField } from '@/components/ui/field';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { BoltIcon } from '@solar-icons/react/bold-duotone/bolt';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFinanceWorkMembers } from '@/hooks/use-finance-work-members';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { automationApi, type AutomationRule, type AutomationRun, type FinanceAction } from '@/lib/api/finance-work';
import { automationLabels, outcomeLabels, workAmount } from '@/lib/finance-work-format';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, formatDateTime } from '@/lib/format';
import { channelLabels } from '@/lib/report-delivery-format';
import { AutomationForm } from './automation-form';

function recurrence(rule: AutomationRule) {
  return rule.interval_days ? `هر ${rule.interval_days.toLocaleString('fa-IR')} روز` : 'یک‌بار';
}

function sourceHref(id: string, action: FinanceAction) {
  const base = `/companies/${id}`;
  if (action.action === 'journal_draft') return `${base}/journals/${action.source_journal_id}`;
  if (action.action === 'journal_approval_routing') return `${base}/journals/${action.journal_id}?version=${action.version}`;
  if (action.action === 'case_assignment' || action.action === 'case_reminder') return `${base}/finance-work?case=${action.case_id}`;
  if (action.action === 'report_delivery') return `${base}/reports/delivery/${action.report_id}/${action.version}`;
  return `${base}/treasury/${action.action === 'payment_reminder' ? 'payables' : 'receivables'}?invoice=${action.invoice_id}`;
}

function outcomeHref(id: string, rule: AutomationRule, run: AutomationRun) {
  if (!run.record_id) return null;
  if (run.outcome === 'draft_created') return `/companies/${id}/journals/${run.record_id}`;
  if (['approval_routed', 'invoice_reminder_created', 'case_assigned', 'case_reminder_due'].includes(run.outcome)) return `/companies/${id}/finance-work?case=${run.record_id}`;
  if (run.outcome === 'delivery_queued') return sourceHref(id, rule.action);
  return null;
}

export function FinanceAutomationView() {
  const { company, can } = useCompany();
  const id = company.company_id;
  const path = `/companies/${id}/finance-work/automation`;
  const router = useRouter();
  const ruleId = useSearchParams().get('rule');
  const [page, setPage] = useState(0);
  const [creating, setCreating] = useState(false);
  const list = useResource(`automation-list:${id}:${page}`, (signal) => automationApi.list(id, page * 50, signal));
  const detail = useResource(ruleId ? `automation-detail:${id}:${ruleId}` : null, (signal) => automationApi.detail(id, ruleId!, signal));
  return <>
    <PageHeader icon={<BoltIcon size={24}/>} title="خودکارسازی" inlineActions actions={
      can('finance_automation', 'create') && <Button icon={<PlusIcon size={18}/>} onClick={() => setCreating(true)}>برنامهٔ جدید</Button>
    }/>
    <Panel className="space-y-4">
      <div className="flex flex-wrap justify-between items-center gap-2">
        {can('finance_automation', 'create') && can('reports', 'view') && can('report_studio', 'view') && can('report_deliveries', 'export') &&
          <ButtonLink variant="secondary" href={`/companies/${id}/reports/studio`}>زمان‌بندی تحویل گزارش</ButtonLink>}
        <Button icon={detailIcon('refresh')} variant="soft" busy={list.loading} onClick={list.reload}>به‌روزرسانی</Button>
      </div>
      {list.loading && !list.data ? <SkeletonRows/> : list.error ? <ErrorState message={errorMessage(list.error)} action={<Button onClick={list.reload}>تلاش مجدد</Button>}/> :
        <Table stickyFirstColumn caption="برنامه‌های خودکار مالی" onBatchComplete={list.reload} emptyContent={<EmptyState icon={<BoltIcon size={40}/>} title="برنامهٔ خودکاری ثبت نشده است"/>}><THead><tr><TH>اقدام</TH><TH>نخستین اجرا</TH><TH>فاصلهٔ اجرا</TH><TH>وضعیت برنامه</TH><TH>آخرین نتیجه</TH></tr></THead><tbody>{list.data?.length ? list.data.map(row => <TR key={row.id} detail={`${path}?rule=${row.id}`}
          batch={can('finance_automation', 'edit') && row.enabled && (row.interval_days || !row.last_run) ? {
            label: `${automationLabels[row.action.action]}، ${formatDateTime(row.first_run_at)}`,
            version: row.version,
            actions: [{
              id: 'cancel', label: 'لغو برنامه', destructive: true, description: 'اجراهای آیندهٔ این برنامه‌ها متوقف می‌شوند.',
              run: () => automationApi.cancel(id, row),
            }],
          } : undefined}><TD className="min-w-40"><TableDataLink className="justify-start px-0 text-start" aria-label={`جزئیات اجرا ${automationLabels[row.action.action]}`} href={`${path}?rule=${row.id}`}>{automationLabels[row.action.action]}</TableDataLink></TD><TD className="whitespace-nowrap">{formatDateTime(row.first_run_at)}</TD><TD>{recurrence(row)}</TD><TD><Badge tone={!row.enabled ? 'warning' : !row.interval_days && row.last_run ? (row.last_run.status === 'succeeded' ? 'success' : 'warning') : 'neutral'}>{!row.enabled ? 'لغو‌شده' : !row.interval_days && row.last_run ? 'اجرا پایان یافته' : 'فعال'}</Badge></TD><TD>{row.last_run ? <><Badge tone={row.last_run.status === 'succeeded' ? 'success' : 'warning'}>{outcomeLabels[row.last_run.outcome] ?? 'نتیجهٔ ثبت‌شده'}</Badge><p className="text-xs text-muted">{formatDateTime(row.last_run.due_at)}</p></> : 'هنوز اجرا نشده'}</TD></TR>) : null}</tbody></Table>}
      {(page > 0 || (list.data?.length ?? 0) >= 50) && <div className="flex gap-2 items-center"><Button variant="secondary" disabled={!page} onClick={() => setPage(page - 1)}>قبلی</Button><span className="text-sm text-muted">صفحهٔ {(page + 1).toLocaleString('fa-IR')}</span><Button variant="secondary" disabled={(list.data?.length ?? 0) < 50} onClick={() => setPage(page + 1)}>بعدی</Button></div>}
    </Panel>
    <DialogPresence>{creating && can('finance_automation', 'create') && <AutomationForm onClose={() => setCreating(false)} onSaved={(row) => { setCreating(false); list.reload(); router.push(`${path}?rule=${row.id}`); }}/>}</DialogPresence>
    <DialogPresence>{ruleId && (detail.data ? <RuleDetail key={detail.data.id} rule={detail.data} onClose={() => router.replace(path)} onUpdated={(row) => { detail.setData(row); list.reload(); }}/> :
      <Dialog open title="جزئیات خودکارسازی" placement="end" onClose={() => router.replace(path)}>{detail.loading ? <SkeletonRows/> : <ErrorState message={errorMessage(detail.error)} action={<Button onClick={detail.reload}>تلاش مجدد</Button>}/>}</Dialog>)}</DialogPresence>
  </>;
}

function RuleDetail({ rule, onClose, onUpdated }: { rule: AutomationRule; onClose: () => void; onUpdated: (rule: AutomationRule) => void }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const members = useFinanceWorkMembers();
  const history = useResource(`automation-history:${id}:${rule.id}:${rule.version}`, signal => automationApi.history(id, rule.id, signal));
  const [cancel, setCancel] = useState(false);
  const form = useFormSubmit('automation-cancel');
  const action = rule.action;
  const completed = !rule.interval_days && (history.data?.length ?? 0) > 0;
  async function stop() {
    const saved = await form.submit(() => automationApi.cancel(id, rule));
    if (saved) { setCancel(false); onUpdated(saved); }
  }
  return <Dialog open title={automationLabels[action.action]} placement="end" size="lg" onClose={onClose}>
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2"><Badge tone={!rule.enabled ? 'warning' : completed ? (history.data?.[0]?.status === 'succeeded' ? 'success' : 'warning') : 'neutral'}>{!rule.enabled ? 'لغو‌شده' : completed ? 'اجرا پایان یافته' : 'برنامه فعال'}</Badge><span className="text-xs text-muted">نسخهٔ {rule.version.toLocaleString('fa-IR')}</span></div>
      <dl className="grid gap-3 text-sm sm:grid-cols-2"><DetailField label="نخستین اجرا" icon={detailIcon('date')}>{formatDateTime(rule.first_run_at)}</DetailField><DetailField label="تکرار" icon={detailIcon('schedule')}>{recurrence(rule)}</DetailField>
        {'owner_membership_id' in action && <DetailField label="مسئول" icon={detailIcon('person')}>{members.ownerName(action.owner_membership_id)}</DetailField>}
        {action.action === 'case_assignment' && <DetailField label="حداقل اثر مالی" icon={detailIcon('amount')}>{workAmount(action.minimum_impact_irr)}</DetailField>}
        {action.action === 'report_delivery' && <><DetailField label="گیرنده" icon={detailIcon('person')}>{members.ownerName(action.recipient_membership_id)}</DetailField><DetailField label="کانال" icon={detailIcon('channel')}>{channelLabels[action.channel]}</DetailField></>}
      </dl>
      {action.action === 'journal_approval_routing' && <div className="space-y-2 text-sm"><p>نسخهٔ ارجاع‌شده {action.version.toLocaleString('fa-IR')} · مهلت {formatDate(action.review_due_on)}</p><p className="text-xs text-muted wrap-anywhere"><bdi>{action.digest}</bdi></p>
        <ul className="space-y-1">{action.tiers.map(row => <li key={row.minimum_debit_irr}>{workAmount(row.minimum_debit_irr)} و بیشتر · {members.ownerName(row.approver_membership_id)}</li>)}</ul></div>}
      <DetailActions><ButtonLink icon={detailIcon('review')} variant="soft" href={sourceHref(id, action)}>بررسی منبع</ButtonLink>
        {rule.enabled && !completed && can('finance_automation', 'edit') && <Button icon={detailIcon('cancel')} variant="destructive" onClick={() => setCancel(true)}>لغو اجرا‌های آینده</Button>}</DetailActions>
      <div className="flex justify-between gap-2 items-center"><PanelTitle>تاریخچهٔ اجرا</PanelTitle><Button icon={detailIcon('refresh')} variant="soft" busy={history.loading} onClick={history.reload}>به‌روزرسانی</Button></div>
      {history.loading ? <SkeletonRows rows={2}/> : history.error ? <ErrorState message={errorMessage(history.error)} action={<Button onClick={history.reload}>تلاش مجدد</Button>}/> :
        <Table caption="اجرا‌های ثبت‌شده" emptyContent={<EmptyState icon={<BoltIcon size={40}/>} title="اجرایی ثبت نشده است"/>}><THead><tr><TH>موعد</TH><TH>وضعیت</TH><TH>نتیجه</TH><TH className="w-px"><span className="sr-only">رکورد</span></TH></tr></THead><tbody>{history.data?.length ? history.data.map(run => <TR key={`${run.due_at}:${run.version}`} detail={outcomeHref(id, rule, run) ?? undefined}><TD className="whitespace-nowrap">{formatDateTime(run.due_at)}</TD><TD><Badge tone={run.status === 'succeeded' ? 'success' : 'warning'}>{run.status === 'succeeded' ? 'انجام‌شده' : 'متوقف‌شده'}</Badge></TD><TD>{outcomeLabels[run.outcome] ?? 'نتیجهٔ ثبت‌شده'}<p className="text-xs text-muted">نسخهٔ {run.version.toLocaleString('fa-IR')}</p></TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${formatDateTime(run.due_at)}`} actions={[...(outcomeHref(id, rule, run) ? [{ id: 'view', label: "مشاهده", href: outcomeHref(id, rule, run)! }] : [])]}/></TD></TR>) : null}</tbody></Table>}
      <DialogPresence>{cancel && <ConfirmDialog open title="لغو برنامهٔ خودکار" description="اجرا‌های آیندهٔ این برنامه متوقف می‌شوند." confirmLabel="لغو برنامه" destructive busy={form.busy} error={form.formError ?? form.fieldErrors.version} onCancel={() => { if (!form.busy) setCancel(false); }} onConfirm={() => void stop()}/>}</DialogPresence>
    </div>
  </Dialog>;
}
