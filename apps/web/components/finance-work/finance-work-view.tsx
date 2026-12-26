'use client';
import { DetailField } from '@/components/ui/field';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { ClipboardTextIcon } from '@solar-icons/react/line-duotone/clipboard-text';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFinanceWorkMembers } from '@/hooks/use-finance-work-members';
import { financeWorkApi, type WorkCase, type WorkKind, type WorkStatus } from '@/lib/api/finance-work';
import { closeApi } from '@/lib/api/fiscal-close';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, formatDateTime } from '@/lib/format';
import { evidenceHref, workAmount, workKindLabels, workStatusLabels } from '@/lib/finance-work-format';
import { WorkCaseForm, WorkEvidenceSummary } from './work-case-form';
import { AutomationAction } from './automation-form';

const pageSize = 50;
const tone = (status: WorkStatus) => status === 'resolved' ? 'success' : status === 'in_progress' ? 'primary' : 'warning';
export function FinanceWorkView() {
  const { company, can } = useCompany();
  const id = company.company_id;
  const path = `/companies/${id}/finance-work`;
  const router = useRouter();
  const search = useSearchParams();
  const caseId = search.get('case');
  const [mine, setMine] = useState(search.get('mine') === 'true');
  const [status, setStatus] = useState<WorkStatus | ''>('');
  const [kind, setKind] = useState<WorkKind | ''>('');
  const [page, setPage] = useState(0);
  const list = useResource(`finance-work:${id}:${mine}:${status}:${kind}:${page}`,
    (signal) => financeWorkApi.list(id, { mine, status, kind, offset: page * pageSize, limit: pageSize }, signal));
  const detail = useResource(caseId ? `finance-case:${id}:${caseId}` : null, (signal) => financeWorkApi.detail(id, caseId!, signal));
  const members = useFinanceWorkMembers();

  return <>
    <PageHeader icon={<ClipboardTextIcon size={24}/>} title="صف کار‌های مالی" actions={<>
      <ButtonLink href={`/companies/${id}`}>میز کار</ButtonLink>
      {can('reports','view') && <ButtonLink href={`/companies/${id}/finance-work/automation`}>خودکارسازی</ButtonLink>}
    </>}/>
    <Panel className="space-y-4">
      <Table stickyFirstColumn caption="کار‌های مالی" actions={<Button variant={mine ? "soft" : "ghost"} aria-pressed={mine} onClick={() => { setMine(!mine); setStatus(''); setPage(0); }}>در انتظار اقدام من</Button>}
        serverFilters={{
          0: { value: kind ? workKindLabels[kind] : '', options: Object.values(workKindLabels), onChange: value => { setKind((Object.entries(workKindLabels).find(([, label]) => label === value)?.[0] ?? '') as WorkKind | ''); setPage(0); } },
          4: { value: status ? workStatusLabels[status] : '', options: Object.entries(workStatusLabels).filter(([value]) => !mine || value !== 'resolved').map(([,label]) => label), onChange: value => { setStatus((Object.entries(workStatusLabels).find(([,label]) => label === value)?.[0] ?? '') as WorkStatus | ''); setPage(0); } },
        }} emptyContent={list.loading ? <SkeletonRows/> : list.error ? <ErrorState message={errorMessage(list.error)} action={<Button onClick={list.reload}>تلاش مجدد</Button>}/> : <EmptyState icon={<ClipboardTextIcon size={40}/>} title={mine ? 'کاری در انتظار اقدام شما نیست' : status || kind ? 'کاری مطابق فیلتر یافت نشد' : 'کار مالی ثبت نشده است'} action={can('reports','create') && !mine && !status && !kind ? <div className="flex flex-wrap justify-center gap-2">{can('journals','view') && <ButtonLink href={`/companies/${id}/journals`}>اسناد حسابداری</ButtonLink>}{can('treasury','view') && <ButtonLink href={`/companies/${id}/treasury/liquidity/forecast`}>پیش‌بینی نقدینگی</ButtonLink>}{can('reconciliation','view') && <ButtonLink href={`/companies/${id}/reconciliation`}>مغایرت‌گیری</ButtonLink>}</div> : undefined}/>  }>
        <THead><tr><TH type="options">کار و شرح</TH><TH>اثر مورد انتظار</TH><TH>مسئول</TH><TH>مهلت</TH><TH>وضعیت</TH></tr></THead>
          <tbody>{(list.data??[]).map((record) => <TR key={record.id} detail={`${path}?case=${record.id}`}>
            <TD className="min-w-44"><TableDataLink className="justify-start px-0 text-start" aria-label={`جزئیات ${workKindLabels[record.evidence.source.kind]} ${record.current.note}`} href={`${path}?case=${record.id}`}>{workKindLabels[record.evidence.source.kind]}</TableDataLink><p className="max-w-64 truncate text-xs text-muted">{record.current.note}</p></TD>
            <TD className="whitespace-nowrap">{workAmount(record.evidence.expected_irr)}</TD><TD>{members.ownerName(record.current.owner_membership_id)}</TD>
            <TD className="whitespace-nowrap">{formatDate(record.current.due_on)}</TD><TD><Badge tone={tone(record.current.status)}>{workStatusLabels[record.current.status]}</Badge></TD>
          </TR>)}</tbody></Table>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button icon={detailIcon('refresh')} variant="soft" busy={list.loading} onClick={list.reload}>به‌روزرسانی</Button>
        {(page > 0 || (list.data?.length ?? 0) >= pageSize) && <div className="flex items-center gap-2"><Button variant="secondary" disabled={!page} onClick={() => setPage(page - 1)}>قبلی</Button><span className="text-sm text-muted">صفحهٔ {(page + 1).toLocaleString('fa-IR')}</span><Button variant="secondary" disabled={(list.data?.length ?? 0) < pageSize} onClick={() => setPage(page + 1)}>بعدی</Button></div>}
      </div>
    </Panel>
    <DialogPresence>{caseId && (detail.data ? <WorkCaseDetail key={detail.data.id} record={detail.data} onClose={() => router.replace(path)} onUpdated={(row) => { detail.setData(row); list.reload(); }} onRefresh={()=>{detail.reload();list.reload();}}/> :
      <Dialog open title="جزئیات کار مالی" onClose={() => router.replace(path)} placement="end">{detail.loading ? <SkeletonRows/> : <ErrorState message={errorMessage(detail.error)} action={<Button onClick={detail.reload}>تلاش مجدد</Button>}/>}</Dialog>)}</DialogPresence>
  </>;
}

export function WorkCaseDetail({ record, onClose, onUpdated, onRefresh }: { record: WorkCase; onClose: () => void; onUpdated: (record: WorkCase) => void; onRefresh: () => void }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const members = useFinanceWorkMembers();
  const history = useResource(`work-history:${id}:${record.id}:${record.current.version}`, signal => financeWorkApi.history(id, record.id, signal));
  const closeHistory = useResource(record.evidence.source.kind === 'close_blocker' && record.evidence.source.source_id ? `work-close-history:${id}:${record.evidence.source.source_id}` : null,
    signal => closeApi.history(id, record.evidence.source.source_id!, signal));
  const [edit, setEdit] = useState(false);
  const href = evidenceHref(id, record.evidence);
  return <Dialog open title={workKindLabels[record.evidence.source.kind]} placement="end" size="lg" onClose={onClose}>
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 items-center"><Badge tone={tone(record.current.status)}>{workStatusLabels[record.current.status]}</Badge><span className="text-xs text-muted">نسخهٔ {record.current.version.toLocaleString('fa-IR')}</span></div>
      <WorkEvidenceSummary evidence={record.evidence}/>
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        <DetailField label="مسئول" icon={detailIcon('person')}>{members.ownerName(record.current.owner_membership_id)}</DetailField>
        <DetailField label="مهلت رسیدگی" icon={detailIcon('schedule')}>{formatDate(record.current.due_on)}</DetailField>
        <DetailField label="اثر مشاهده‌شده" icon={detailIcon('amount')}>{workAmount(record.current.observed_irr)}</DetailField>
        <DetailField label="اختلاف با اثر مورد انتظار" icon={detailIcon('difference')}>{workAmount(record.current.difference_irr)}</DetailField>
      </dl>
      <p className="text-sm whitespace-pre-wrap">{record.current.note}</p>
      <p className="text-xs text-muted wrap-anywhere">نسخهٔ مدرک: <bdi>{record.evidence.source_version}</bdi></p>
      <DetailActions>
        {href && <ButtonLink icon={detailIcon('review')} variant="soft" href={href}>بررسی منبع</ButtonLink>}
        {can('reports','edit') && <Button icon={detailIcon('edit')} onClick={() => setEdit(true)}>ثبت نتیجه یا تغییر مسئول</Button>}
        {record.current.status !== 'resolved' && <AutomationAction variant="ghost" icon={detailIcon('automation')} context={{ kind: 'case', record }}/>}
      </DetailActions>
      {closeHistory.loading && <SkeletonRows rows={2}/>}
      {!!closeHistory.error && <ErrorState message={errorMessage(closeHistory.error)} action={<Button onClick={closeHistory.reload}>تلاش مجدد</Button>}/>}
      {closeHistory.data && <section className="space-y-2"><PanelTitle>شواهد کنترل پایان دوره</PanelTitle>{closeHistory.data.map(row => <div key={row.version} className="border-b border-border py-2 text-sm"><p>{row.note}</p><p className="text-xs text-muted">{formatDateTime(row.created_at)} · نسخهٔ {row.version.toLocaleString('fa-IR')}</p></div>)}</section>}
      <section className="space-y-2"><PanelTitle>تاریخچهٔ رسیدگی</PanelTitle>
        {history.loading ? <SkeletonRows rows={2}/> : history.error ? <ErrorState message={errorMessage(history.error)} action={<Button onClick={history.reload}>تلاش مجدد</Button>}/> : <ol className="space-y-3">{history.data?.map((row) => <li key={row.version} className="rounded-control border border-border p-3 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2"><Badge tone={tone(row.status)}>{workStatusLabels[row.status]}</Badge><span className="text-xs text-muted">{formatDateTime(row.created_at)} · نسخهٔ {row.version.toLocaleString('fa-IR')}</span></div>
          <p className="my-2 whitespace-pre-wrap">{row.note}</p><p className="text-xs text-muted">مسئول {members.ownerName(row.owner_membership_id)} · ثبت‌کننده {members.actorName(row.actor_id)} · مهلت {formatDate(row.due_on)}</p>
          {row.observed_irr !== null && <p className="mt-1">اثر مشاهده‌شده {workAmount(row.observed_irr)} · اختلاف {workAmount(row.difference_irr)}</p>}
        </li>)}</ol>}
      </section>
      <DialogPresence>{edit && <WorkCaseForm record={record} onClose={() => setEdit(false)} onSaved={(row) => { setEdit(false); onUpdated(row); }} onRefresh={()=>{setEdit(false);onRefresh();}}/>}</DialogPresence>
    </div>
  </Dialog>;
}
