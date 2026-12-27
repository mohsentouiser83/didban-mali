'use client';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { TableDownloadMenu } from '@/components/ui/workbook-export-link';
import { Chart2Icon as ChartBarIcon } from '@solar-icons/react/bold-duotone/chart-2';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { DetailField, FormMessage, TextAreaField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { reportStatistics } from './report-statistics';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import { studioApi, type StudioDefinition, type StudioSaved } from '@/lib/api/report-studio';
import { standardReportsApi } from '@/lib/api/standard-reports';
import { toPersianDigits } from '@/lib/format';

import { StudioEvidenceDialog, type StudioEvidenceSelection } from './report-studio-evidence';
import { ReportDashboardDialog } from './report-dashboard-dialog';
import { StudioEditor } from './report-studio-editor';
import { StudioCoverage, StudioResult } from './report-studio-result';
import { reportArchiveBatch } from './report-archive';
import { ReportTable } from './standard-report-panel';

type Selection = { id: string; version: number; latest: number };

export function ReportStudioView({ initialReportId, initialVersion, initialCreate = false, initialDashboard = false }: { initialReportId?: string; initialVersion?: number; initialCreate?: boolean; initialDashboard?: boolean }) {
  const { company, access, can } = useCompany();
  const { period } = useCompanyPeriod();
  const router = useRouter();
  const [startCreating, setStartCreating] = useState(initialCreate);
  const id = company.company_id;
  const [selected, setSelection] = useState<Selection>();
  const [useInitial, setUseInitial] = useState(Boolean(initialReportId));
  const [proposing, setProposing] = useState(false);
  const [editing, setEditing] = useState<StudioDefinition>();
  const [editBase, setEditBase] = useState<StudioSaved>();
  const list = useResource(`studio-list:${id}`, (signal) => studioApi.list(id, signal));
  const initial = useInitial ? list.data?.find((item) => item.id === initialReportId) : undefined;
  const selection = selected ?? (initial ? { id: initial.id, latest: initial.version, version: initialVersion ?? initial.version } : useInitial && initialReportId && initialVersion ? { id: initialReportId, latest: 0, version: initialVersion } : undefined);
  const sources = useResource(`studio-catalog:${id}`, (signal) => standardReportsApi.catalog(id, signal));
  const branches = useResource(can('branches', 'view') ? `studio-branches:${id}` : null, (signal) => accessApi.listBranches(id, { signal }));
  const record = useResource(selection ? `studio-record:${id}:${selection.id}:${selection.version}` : null, (signal) => studioApi.read(id, selection!.id, selection!.version, signal));
  const sourceOptions = Object.entries(sources.data ?? {}).map(([value, label]) => ({ value, label }));
  const branchOptions = (branches.data ?? []).filter((item) => access?.branch_scope !== 'selected' || access.branch_ids.includes(item.id)).map(({ id: value, name: label }) => ({ value, label }));

  function newReport() {
    if (!sourceOptions.length) return;
    setUseInitial(false);
    setSelection(undefined);
    setEditBase(undefined);
    setEditing({ title: '', source: '', period: { fiscal_year: period?.fiscal_year ?? null }, visibility: 'personal', presentation: 'report', mode: 'fixed', widgets: [], default_for_profiles: [] });
  }
  if (startCreating && sourceOptions.length && can('report_studio', 'create')) {
    setStartCreating(false);
    newReport();
  }
  function edit(saved: StudioSaved) {
    setEditing(saved.definition);
    setEditBase(saved);
  }
  function saved(result: StudioSaved) {
    if (result.version === selection?.version && !initialDashboard) return;
    router.replace(`/companies/${id}/reports/studio?report=${result.id}&version=${result.version}`);
  }
  function openReport(item: { id: string; version: number }) {
    setSelection({ id: item.id, version: item.version, latest: item.version });
  }

  function backToList() {
    setEditing(undefined);
    setEditBase(undefined);
    setUseInitial(false);
    setSelection(undefined);
    list.reload();
  }

  return <>
    <PageHeader icon={<ChartBarIcon size={24} />} title={editing ? editBase ? 'ویرایش گزارش' : 'افزودن گزارش' : record.data?.definition.title ?? 'گزارش‌ساز'} actions={<>
      {!selection && !editing && can('report_studio', 'create') && period ? <Button variant="secondary" onClick={() => setProposing(true)}>ساخت از درخواست متنی</Button> : null}
      {!selection && !editing && can('report_studio', 'create') ? <Button icon={<PlusIcon size={18}/>} disabled={!sourceOptions.length} onClick={newReport}>افزودن گزارش</Button> : null}
    </>} />
    <DialogPresence>{proposing && period && <TextReportProposal companyId={id} year={period.fiscal_year} branches={branchOptions} branchRequired={access?.branch_scope === 'selected'} onClose={() => setProposing(false)}
      onChoose={(definition) => { setProposing(false); setUseInitial(false); setSelection(undefined); setEditBase(undefined); setEditing({ ...definition, presentation: "report", mode: "fixed", default_for_profiles: [] }); }} />}</DialogPresence>
    {useInitial && list.data && !initial && !selection ? <Panel><ErrorState message="گزارش درخواست‌شده در دسترس نیست." action={<Button variant="secondary" onClick={backToList}>گزارش‌های ذخیره‌شده</Button>} /></Panel> : null}
    {sources.error ? <Panel><ErrorState message={errorMessage(sources.error)} action={<Button variant="secondary" onClick={sources.reload}>تلاش مجدد</Button>} /></Panel> : null}
    {editing ? <StudioEditor key={editBase ? `${editBase.id}:${editBase.version}` : 'new'} initial={editing} saved={editBase} sources={sourceOptions} branches={branchOptions} onSaved={saved} onCancel={() => { if (initialCreate && !editBase) router.push(`/companies/${id}/reports`); else { setEditing(undefined); setEditBase(undefined); } }} /> : selection ? (
      record.loading ? <Panel><SkeletonRows /></Panel> : record.error ? <Panel><ErrorState message={errorMessage(record.error)} action={<Button onClick={record.reload}>تلاش مجدد</Button>} /></Panel> : record.data ? (
        <SavedReport key={`${record.data.id}:${record.data.version}`} saved={record.data} latest={selection.latest} onEdit={edit} initialDashboard={initialDashboard && !selected} onSaved={saved}
          onVersion={(version) => setSelection({ ...selection, version })} onApproved={(result) => { record.setData(result); list.reload(); }} />
      ) : null
    ) : <Panel className="space-y-3" aria-label="گزارش‌های ذخیره‌شده">
      {list.loading && !list.data ? <SkeletonRows /> : list.error ? <ErrorState message={errorMessage(list.error)} action={<Button variant="secondary" onClick={list.reload}>تلاش مجدد</Button>} /> : <Table stickyFirstColumn caption="گزارش‌ها و داشبورد‌های ذخیره‌شده" onBatchComplete={list.reload} statistics={reportStatistics} emptyContent={<EmptyState icon={<ChartBarIcon size={40} />} title="گزارشی ذخیره نشده است" />}><THead><tr><TH>عنوان</TH><TH>نوع</TH><TH>مبنا</TH><TH>نسخه</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
        <tbody>{list.data?.length ? list.data.map((item) => <TR key={item.id} batch={reportArchiveBatch(id, item)} statistics={{ groups: [item.presentation, item.mode] }} detail={() => openReport(item)}>
          <TD className="min-w-40 font-medium">{item.title}{item.access_default ? <p className="text-xs text-muted">پیش‌فرض دسترسی</p> : null}</TD>
          <TD>{item.presentation === 'dashboard' ? 'داشبورد' : 'گزارش'}</TD><TD>{item.mode === 'live' ? 'زنده' : 'ثابت'}</TD>
          <TD>{toPersianDigits(String(item.version))}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${item.title}`} actions={[{ id: 'view', label: "مشاهده", onSelect: () => openReport(item) }]}/></TD>
        </TR>) : null}</tbody></Table>}
    </Panel>}
  </>;
}

function TextReportProposal({ companyId, year, branches, branchRequired, onClose, onChoose }: {
  companyId: string; year: number; branches: { value: string; label: string }[]; branchRequired: boolean; onClose: () => void; onChoose: (definition: StudioDefinition) => void;
}) {
  const [text, setText] = useState('');
  const [branch, setBranch] = useState('');
  const [proposal, setProposal] = useState<Awaited<ReturnType<typeof studioApi.propose>>>();
  const form = useFormSubmit('report-proposal');
  async function propose() {
    const result = await form.submit(() => studioApi.propose(companyId, text, { fiscal_year: year, branch_id: branch || null }));
    if (result) setProposal(result);
  }
  return <Dialog open title="ساخت گزارش از درخواست متنی" onClose={() => { if (!form.busy) onClose(); }} size="lg"
    footer={<><Button variant="secondary" busy={form.busy} disabled={!text.trim() || (branchRequired && !branch)} onClick={() => void propose()}>دریافت پیشنهاد</Button>
      <Button disabled={!proposal || form.busy} onClick={() => { if (proposal) onChoose(proposal.definition); }}>بازبینی تعریف در گزارش‌ساز</Button></>}>
    <div className="space-y-3">
      <TextAreaField id="report-proposal-text" label="درخواست گزارش" required placeholder="گزارش فروش بر اساس تاریخ" maxLength={500}
        value={text} error={form.fieldErrors.text} onChange={(e) => { setText(e.target.value); setProposal(undefined); }} />
      <p className="text-sm text-muted">سال مالی {toPersianDigits(String(year))}</p>
      {branches.length > 0 && <SelectField id="report-proposal-branch" label="شعبه" required={branchRequired} value={branch}
        options={[{ value: '', label: 'همهٔ شعب مجاز' }, ...branches]} onChange={(e) => { setBranch(e.target.value); setProposal(undefined); }} />}
      <FormMessage>{form.formError}</FormMessage>
      {proposal && <><p className="font-medium">{proposal.definition.title}</p><p className="text-sm text-muted">نسخهٔ تفسیر {proposal.interpretation_version}</p>
        <StudioCoverage report={proposal.preview} />
        <ReportTable report={proposal.preview} /></>}
    </div>
  </Dialog>;
}

function SavedReport({ saved, latest, onEdit, onVersion, onApproved, initialDashboard, onSaved }: {
  initialDashboard: boolean; onSaved: (result: StudioSaved) => void;
  saved: StudioSaved; latest: number; onEdit: (saved: StudioSaved) => void; onVersion: (version: number) => void; onApproved: (saved: StudioSaved) => void;
}) {
  const { company, can } = useCompany();
  const [dashboard, setDashboard] = useState(initialDashboard);
  const editable = saved.version === latest && saved.can_edit && can('report_studio', 'edit');
  const [approving, setApproving] = useState(false);
  const [evidence, setEvidence] = useState<StudioEvidenceSelection>();
  const [live, setLive] = useState(false);
  const current = useResource(live ? `studio-live:${company.company_id}:${saved.id}` : null, (signal) => studioApi.current(company.company_id, saved.id, signal));
  const form = useFormSubmit('studio-approve');
  const hasPayroll = saved.definition.source === 'payroll' || saved.definition.widgets.some((widget) => widget.source === 'payroll');
  const canExport = can('report_studio', 'export') && (!hasPayroll || can('payroll', 'export'));
  const tableExport = !saved.definition.widgets.length || (saved.definition.widgets.length === 1 && saved.definition.widgets[0].chart === 'table');
  const exportControl = !live && canExport ? <TableDownloadMenu label="نسخه گزارش" options={(['xlsx','pdf','csv'] as const).map(format => ({ format, href: studioApi.exportUrl(company.company_id, saved, format) }))}/> : null;
  async function approve() {
    const result = await form.submit(() => studioApi.approve(company.company_id, saved));
    if (result) { setApproving(false); onApproved(result); }
  }
  return <>
    <Panel className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {!live ? <Badge tone={saved.approved_by ? 'success' : 'warning'}>{saved.approved_by ? 'تأیید‌شده' : 'در انتظار تأیید'}</Badge> : null}
          {saved.definition.presentation === 'dashboard' && <Badge>داشبورد</Badge>}
          <Badge>{saved.definition.visibility === 'shared' ? 'مشترک' : 'شخصی'}</Badge>
          <Badge>{live ? 'نمایش زنده' : saved.definition.mode === 'live' ? 'نسخهٔ ثبت‌شدهٔ داشبورد زنده' : 'نسخهٔ ثابت'}</Badge>
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-[minmax(0,12rem)_minmax(0,1fr)]">
        <SelectField id="studio-version" label="نسخهٔ گزارش" icon={detailIcon('version')} value={String(saved.version)}
          options={Array.from({ length: Math.max(latest, saved.version) }, (_, index) => ({
            value: String(Math.max(latest, saved.version) - index),
            label: toPersianDigits(String(Math.max(latest, saved.version) - index)),
          }))} onChange={(event) => onVersion(Number(event.target.value))} />
        <dl><DetailField label="اثر انگشت نسخه" icon={detailIcon('fingerprint')}>
          <bdi className="font-mono text-xs">{saved.digest}</bdi>
        </DetailField></dl>
      </div>
      <DetailActions>
          {saved.version === latest && saved.definition.mode === 'live' ? <Button variant="soft" icon={detailIcon('refresh')} onClick={() => setLive((value) => !value)}>{live ? 'نمایش نسخهٔ ثابت' : 'مشاهدهٔ زنده'}</Button> : null}
          {!live && editable ? <Button variant="soft" icon={detailIcon('settings')} onClick={() => setDashboard(true)}>{saved.definition.presentation === 'dashboard' ? 'تنظیمات داشبورد' : 'تنظیم به‌عنوان داشبورد'}</Button> : null}
          {!live && editable ? <Button icon={detailIcon('edit')} variant="soft" onClick={() => onEdit(saved)}>ویرایش تعریف</Button> : null}
          {!live && saved.version === latest && !saved.approved_by && can('report_studio', 'approve') ? <Button icon={detailIcon('status')} onClick={() => setApproving(true)}>تأیید نسخه</Button> : null}
          {!live && canExport ? <ButtonLink variant={!saved.approved_by && saved.version === latest && can('report_studio', 'approve') ? 'soft' : 'primary'} icon={detailIcon('source')} href={`/companies/${company.company_id}/reports/delivery/${saved.id}/${saved.version}`}>ارسال و زمان‌بندی</ButtonLink> : null}
          {!tableExport ? exportControl : null}
      </DetailActions>
    </Panel>
    {live ? <><FormMessage tone="warning">نمایش زنده بر اساس داده‌های جاری؛ تأیید و خروجی مربوط به نسخهٔ ثبت‌شده است.</FormMessage>{current.loading ? <Panel><SkeletonRows /></Panel> : current.error ? <Panel><ErrorState message={errorMessage(current.error)} action={<Button onClick={current.reload}>تلاش مجدد</Button>} /></Panel> : current.data ? <><Button icon={detailIcon('refresh')} variant="soft" onClick={current.reload}>به‌روزرسانی</Button><StudioResult showTitle={false} report={current.data.report} definition={current.data.definition} capture={{ id: current.data.id, version: current.data.version, live: true }} /></> : null}</> : <StudioResult showTitle={false} report={saved.report} definition={saved.definition} actions={tableExport ? exportControl : null} capture={{ id: saved.id, version: saved.version }} onEvidence={setEvidence} />}
    <DialogPresence>{dashboard && editable && <ReportDashboardDialog saved={saved} onSaved={result => { setDashboard(false); onSaved(result); }} onClose={() => setDashboard(false)} />}</DialogPresence>
    <DialogPresence>{evidence ? <StudioEvidenceDialog saved={saved} selection={evidence} onClose={() => setEvidence(undefined)} /> : null}</DialogPresence>
    <DialogPresence>{approving ? <Dialog open title="تأیید نسخهٔ گزارش" onClose={() => { if (!form.busy) setApproving(false); }} footer={<Button busy={form.busy} onClick={approve}>تأیید نسخه {toPersianDigits(String(saved.version))}</Button>}>
      <div className="space-y-3"><p>گزارش «{saved.definition.title}» با همین نسخه و اثر انگشت تأیید می‌شود.</p><p className="text-xs wrap-anywhere"><bdi>{saved.digest}</bdi></p><FormMessage>{form.formError}</FormMessage></div>
    </Dialog> : null}</DialogPresence>
  </>;
}
