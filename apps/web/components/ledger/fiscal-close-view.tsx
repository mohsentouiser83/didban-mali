'use client';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { FolderOpenIcon } from '@solar-icons/react/line-duotone/folder-open';
import { FoldersIcon } from '@solar-icons/react/line-duotone/folders';
import { HourglassIcon } from '@solar-icons/react/line-duotone/hourglass';
import { LockIcon } from '@solar-icons/react/line-duotone/lock';
import { VerifiedCheckIcon as SealCheckIcon } from '@solar-icons/react/line-duotone/verified-check';
import { LayersIcon as StackIcon } from '@solar-icons/react/line-duotone/layers';
import { UsersGroupTwoRoundedIcon as UsersIcon } from '@solar-icons/react/line-duotone/users-group-two-rounded';
import { detailIcon } from '@/components/ui/detail';

import { SectionTabs } from '@/components/ui/section-tabs';

import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { Badge } from '@/components/ui/badge';
import { FinanceRowActions } from '@/components/finance-work/finance-row-actions';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { DetailField, FormMessage, TextAreaField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { closeApi, type CloseCase, type CloseCheck } from '@/lib/api/fiscal-close';
import { periodsApi } from '@/lib/api/periods';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, formatDateTime } from '@/lib/format';
import { FiscalMonthsDialog, PeriodEventList } from './fiscal-months-dialog';
import { CreatePeriodDialog, PeriodLockDialog } from './fiscal-periods-view';
import { CloseChecksTable, ClosePagination, controlLabels, digits } from './fiscal-close-shared';

export function useFiscalCloseAccess() {
  const { can, access } = useCompany();
  return access?.branch_scope === 'all' && ['periods', 'payroll', 'reports', 'reconciliation', 'journals'].every(module => can(module, 'view'));
}

export function FiscalCloseView({ year, embedded = false }: { year: number; embedded?: boolean }) {
  const { company: { company_id: id }, can } = useCompany();
  const [section, setSection] = useState(embedded ? 'carry' : 'checks');
  const router = useRouter(), periods = useCompanyPeriod();
  const period = periods.data?.periods.find(row => row.fiscal_year === year);
  const permitted = useFiscalCloseAccess();
  const key = permitted && period ? `${id}:${year}:${period.version}` : null;
  const [lockTarget, setLockTarget] = useState(false);
  const [dialog, setDialog] = useState<'months' | 'lock' | 'draft' | 'package' | 'history' | 'nextYear' | null>(null);
  const [caseDialog, setCaseDialog] = useState<{ check: CloseCheck } | { row: CloseCase } | null>(null);
  const [detailCheck, setDetailCheck] = useState<CloseCheck | null>(null);
  const [historyCase, setHistoryCase] = useState<CloseCase | null>(null);
  const [casesPage, setCasesPage] = useState(0), [packagePage, setPackagePage] = useState(0);
  const readiness = useResource(key && `close-readiness:${key}`, signal => closeApi.readiness(id, year, signal));
  const months = useResource(key && `close-months:${key}`, signal => periodsApi.months(id, year, signal));
  const carries = useResource(key && `close-carries:${key}`, signal => closeApi.carryforwards(id, year, signal));
  const cases = useResource(key && `close-cases:${key}:${casesPage}`, signal => closeApi.cases(id, year, casesPage * 50, signal));
  const packages = useResource(key && `close-packages:${key}:${packagePage}`, signal => closeApi.packages(id, year, packagePage * 50, signal));
  const members = useResource(permitted && can('members', 'view') ? `close-members:${id}` : null, signal => accessApi.listMembers(id, { signal }));
  const history = useResource(dialog === 'history' && key ? `close-history:${key}` : null, signal => periodsApi.history(id, year, signal));
  const caseHistory = useResource(historyCase ? `close-case-history:${id}:${historyCase.id}` : null, signal => closeApi.history(id, historyCase!.id, signal));
  const base = `/companies/${id}/settings/periods`, path = `${base}/${year}`, journalPath = `/companies/${id}/journals`;
  const closedMonths = months.data?.filter(row => row.is_closed).length;
  const hasNextYear = periods.data?.periods.some(row => row.fiscal_year === year + 1);
  const needsReview = (row: CloseCheck) => ['differences', 'attention', 'incomplete'].includes(row.status);
  const reviewCount = readiness.data?.controls.filter(needsReview).length;
  const ownerName = (owner: string) => members.data?.find(row => row.membership_id === owner)?.display_name ?? owner;
  const packageForm = useFormSubmit('close-package');
  const [packageKey, setPackageKey] = useState('');
  function refresh() { periods.reload(); readiness.reload(); months.reload(); carries.reload(); cases.reload(); packages.reload(); }
  async function createPackage() {
    if (!period || !period.is_closed) return;
    const result = await packageForm.submit(() => closeApi.createPackage(id, year, period.version, packageKey));
    if (result) router.push(`${path}/packages/${result.version}`);
  }
  return <>{!embedded && <PageHeader icon={<CalendarBlankIcon size={24}/>} title={`آمادگی بستن سال مالی ${digits(year)}`}/>}
    {!permitted ? <ErrorState message="بررسی پایان دوره به دسترسی تمام شعب، حقوق و دستمزد، گزارش‌ها، مغایرت‌گیری و اسناد حسابداری نیاز دارد."/> : !period ? periods.loading ? <SkeletonRows/> : <ErrorState message="سال مالی در دسترس نیست." action={<Button onClick={periods.reload}>تلاش مجدد</Button>}/> : <>
      <Panel className="grid gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <PanelTitle>سال مالی {digits(year)}</PanelTitle>
          <dl className="flex flex-wrap gap-4">
            <DetailField label="دورهٔ مالی" icon={detailIcon('period')}>{formatDate(period.start_date)} تا {formatDate(period.end_date)}</DetailField>
            <DetailField label="نسخه" icon={detailIcon('version')}>{digits(period.version)}</DetailField>
          </dl>
        </div>
        <div className="grid gap-3 lg:grid-cols-2">
          <section className="grid content-start gap-2 rounded-control border border-border bg-surface p-3">
            <h3 className="text-sm font-medium">سند اختتامیه</h3>
            {!period.is_closed && !hasNextYear && <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm text-warning">سال مالی {digits(year + 1)} تعریف نشده است.</p>
              {can('periods', 'create') && <Button variant="soft" icon={detailIcon('add')} disabled={periods.loading || Boolean(periods.error)}
                onClick={() => setDialog('nextYear')}>تعریف سال {digits(year + 1)}</Button>}
            </div>}
            {readiness.error ? <ErrorState message={errorMessage(readiness.error)} action={<Button onClick={readiness.reload}>تلاش مجدد</Button>}/>
              : readiness.loading ? <p className="text-sm text-muted">در حال بررسی کنترل‌ها…</p>
              : <div className="flex flex-wrap items-center justify-between gap-2">
                <p className={reviewCount ? 'text-sm text-warning' : 'text-sm text-muted'}>
                  {reviewCount ? `${digits(reviewCount)} کنترل نیازمند بررسی` : 'کنترل‌ها بررسی شدند'}
                </p>
                <Button variant="ghost" icon={detailIcon('review')} onClick={() => {
                  setSection('checks');
                  requestAnimationFrame(() => document.getElementById('close-checks')?.focus());
                }}>{reviewCount ? `بررسی ${digits(reviewCount)} مورد` : 'مشاهدهٔ کنترل‌ها'}</Button>
              </div>}
          </section>
          <section className="grid content-start gap-2 rounded-control border border-border bg-surface p-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-medium">قفل سال مالی</h3>
              <Badge tone={period.is_closed ? 'neutral' : 'success'}>{period.is_closed ? 'سال بسته' : 'سال باز'}</Badge>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm">{months.loading ? 'در حال دریافت وضعیت ماه‌ها…' : closedMonths === undefined ? 'وضعیت ماه‌ها در دسترس نیست' : `${digits(closedMonths)} از ۱۲ ماه بسته`}</span>
              <Button icon={detailIcon('period')} variant="soft" onClick={() => setDialog('months')}>مشاهدهٔ ماه‌ها</Button>
            </div>
            {Boolean(months.error) && <ErrorState message={errorMessage(months.error)} action={<Button onClick={months.reload}>تلاش مجدد</Button>}/>}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Button icon={detailIcon('history')} variant="ghost" onClick={() => setDialog('history')}>تاریخچه قفل سال</Button>
              {can('periods', 'approve') && (period.is_closed || closedMonths === 12) && <Button
                icon={detailIcon('status')} variant={period.is_closed ? 'primary' : 'destructive'} disabled={periods.loading || Boolean(periods.error || months.error) || months.loading} onClick={() => {
                  setLockTarget(!period.is_closed);
                  setDialog('lock');
                }}>{period.is_closed ? 'بازگشایی سال' : 'بستن سال'}</Button>}
            </div>
            {!period.is_closed && closedMonths !== undefined && closedMonths !== 12 && <p className="text-sm text-warning">برای بستن سال باید همهٔ ماه‌ها بسته باشند.</p>}
          </section>
        </div>
        {Boolean(periods.error) && <ErrorState message={errorMessage(periods.error)} action={<Button onClick={periods.reload}>تلاش مجدد</Button>}/>}
      </Panel>
      <SectionTabs label="بستن سال مالی" value={section} onChange={setSection} sections={[
        { value: "checks", label: "کنترل‌ها", content: <>
          <Panel id="close-checks" tabIndex={-1} className="grid scroll-mt-28 gap-3"><div className="flex flex-wrap justify-between gap-2 items-center"><PanelTitle>چک‌لیست تطبیق پایان دوره</PanelTitle><Button icon={detailIcon('refresh')} variant="soft" busy={readiness.loading} onClick={refresh}>بازخوانی کنترل‌ها</Button></div>{readiness.loading ? <SkeletonRows/> : readiness.error ? <ErrorState message={errorMessage(readiness.error)} action={<Button onClick={readiness.reload}>تلاش مجدد</Button>}/> : readiness.data && <><div className="flex flex-wrap gap-2"><Badge tone="success">{digits(readiness.data.controls.filter(row => row.status === 'matched').length)} تطبیق‌شده</Badge><Badge tone="warning">{digits(readiness.data.controls.filter(row => row.status === 'differences').length)} دارای اختلاف</Badge><Badge>{digits(readiness.data.controls.filter(row => row.status === 'incomplete' || row.status === 'attention').length)} نیازمند بررسی</Badge></div><p className="text-sm text-muted">مبنای کنترل تا {formatDate(readiness.data.through_date)}</p><CloseChecksTable checks={[...readiness.data.controls].sort((a, b) => Number(needsReview(b)) - Number(needsReview(a)))} actions={check => { const tracked = cases.data?.find(row => row.control === check.control && row.evidence_key === check.evidence_key); return <div className="flex flex-wrap gap-1"><Button variant="ghost" onClick={() => setDetailCheck(check)}>شواهد</Button>{['inventory','receivables','payables','bank'].includes(check.control) && <ButtonLink variant="ghost" href={`/companies/${id}/reconciliation/${({ inventory:'inventory',receivables:'receipt',payables:'payment',bank:'bank-status' } as Record<string,string>)[check.control]}?through=${readiness.data?.through_date ?? period.end_date}`}>مغایرت‌گیری</ButtonLink>}{tracked ? <Badge tone={tracked.current.status === 'resolved' ? 'success' : 'warning'}>{tracked.current.status === 'resolved' ? 'رسیدگی‌شده' : 'دارای مسئول'}</Badge> : can('reconciliation', 'edit') && can('members', 'view') && check.evidence_key && ['differences', 'attention', 'incomplete'].includes(check.status) ? <Button variant="secondary" onClick={() => setCaseDialog({ check })}>تعیین مسئول</Button> : null}</div>; }}/></>}
          </Panel>
        </> },
        { value: "cases", label: "پرونده‌های مغایرت", content: <>
          <Panel className="grid gap-3"><PanelTitle>پرونده‌های مغایرت</PanelTitle>{cases.loading ? <SkeletonRows/> : cases.error ? <ErrorState message={errorMessage(cases.error)} action={<Button onClick={cases.reload}>تلاش مجدد</Button>}/> : <Table stickyFirstColumn caption="پرونده‌های رسیدگی پایان دوره"
        statistics={{ page: true, metrics: [
          { label: 'تعداد پرونده‌ها', kind: 'count', icon: FoldersIcon },
          { label: 'باز', kind: 'count', icon: FolderOpenIcon, group: 'open' },
          { label: 'رسیدگی‌شده', kind: 'count', icon: CheckCircleIcon, group: 'resolved' },
          { label: 'مسئولان رسیدگی', kind: 'distinct', icon: UsersIcon, by: 'owner' },
        ] }} className="[&_table]:min-w-[660px]" emptyContent={<EmptyState icon={<CalendarBlankIcon size={40}/>} title="پرونده مغایرتی ثبت نشده است"/>}><THead><tr><TH>کنترل و شرح</TH><TH>مسئول</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{cases.data?.length ? cases.data.map(row => <TR key={row.id} statistics={{ groups: [row.current.status], ids: { owner: row.current.owner_membership_id } }} detail={() => setHistoryCase(row)}><TD>{controlLabels[row.control]}<p className="text-xs text-muted">{row.description}</p></TD><TD className="break-all">{ownerName(row.current.owner_membership_id)}</TD><TD value={row.current.status === 'resolved' ? 'رسیدگی‌شده' : 'باز'}><Badge tone={row.current.status === 'resolved' ? 'success' : 'warning'}>{row.current.status === 'resolved' ? 'رسیدگی‌شده' : 'باز'}</Badge></TD><TD className="w-px whitespace-nowrap text-end"><FinanceRowActions label={`عملیات ${controlLabels[row.control]} ${row.description}`} work={row.current.status==='open' ? {kind:'close_blocker',source_id:row.id} : undefined}
      actions={[{id:'history',label:'تاریخچه',onSelect:()=>setHistoryCase(row)}, ...(can('reconciliation','edit') && can('members','view') ? [{id:'review',label:'بازبینی',onSelect:()=>setCaseDialog({row})}] : [])]} /></TD></TR>) : null}</tbody></Table>}<ClosePagination page={casesPage} setPage={setCasesPage} length={cases.data?.length ?? 0}/></Panel>
        </> },
        { value: "carry", label: "اختتامیه و انتقال مانده", content: <>
          <Panel className="grid gap-3"><div className="flex flex-wrap justify-between items-center gap-2"><PanelTitle>اختتامیه و انتقال مانده</PanelTitle>{!period.is_closed && can('journals', 'create') && <Button icon={detailIcon('edit')} variant="primary" disabled={!readiness.data || readiness.loading || Boolean(readiness.error || periods.error) || periods.loading || !hasNextYear} onClick={() => setDialog('draft')}>تهیه پیش‌نویس اختتامیه</Button>}</div><p className="text-sm text-muted">ثبت قطعی اختتامیه، پیش‌نویس افتتاحیه سال بعد را بر مبنای همان نسخه ایجاد می‌کند. ثبت قطعی افتتاحیه مستقل است.</p>{carries.loading ? <SkeletonRows/> : carries.error ? <ErrorState message={errorMessage(carries.error)} action={<Button onClick={carries.reload}>تلاش مجدد</Button>}/> : <Table caption="سوابق انتقال مانده" emptyContent={<EmptyState title="انتقال مانده ثبت نشده است." />}><THead><tr><TH>اختتامیه</TH><TH>افتتاحیه</TH><TH>سال مقصد</TH><TH>زمان ایجاد</TH></tr></THead><tbody>{carries.data?.length ? carries.data.map(row => <TR key={row.closing_journal_id}><TD><TableDataLink href={`${journalPath}/${row.closing_journal_id}`}>سند اختتامیه</TableDataLink></TD><TD>{row.opening_journal_id ? <TableDataLink href={`${journalPath}/${row.opening_journal_id}`}>سند افتتاحیه</TableDataLink> : 'مانده قابل انتقال ندارد'}</TD><TD>{digits(row.target_year)}</TD><TD>{formatDateTime(row.created_at)}</TD></TR>) : null}</tbody></Table>}</Panel>
        </> },
        { value: "packages", label: "بسته‌های پایان دوره", content: <>
          <Panel className="grid gap-3"><div className="flex flex-wrap justify-between items-center gap-2"><PanelTitle>بسته‌های ثابت پایان دوره</PanelTitle>{can('reports', 'create') && <Button icon={detailIcon('add')} variant="primary" disabled={!period.is_closed} onClick={() => { setPackageKey(crypto.randomUUID()); packageForm.clearErrors(); setDialog('package'); }}>ایجاد بسته پایان دوره</Button>}</div>{!period.is_closed && <p className="text-sm text-muted">ایجاد نسخه جدید پس از بستن سال مالی امکان‌پذیر است.</p>}{packages.loading ? <SkeletonRows/> : packages.error ? <ErrorState message={errorMessage(packages.error)} action={<Button onClick={packages.reload}>تلاش مجدد</Button>}/> : <Table caption="نسخه‌های بسته پایان دوره"
        statistics={{ page: true, metrics: [
          { label: 'تعداد نسخه‌ها', kind: 'count', icon: StackIcon },
          { label: 'تأیید‌شده', kind: 'count', icon: SealCheckIcon, group: 'approved' },
          { label: 'در انتظار تأیید', kind: 'count', icon: HourglassIcon, group: 'pending' },
          { label: 'نسخه‌های قفل سال', kind: 'distinct', icon: LockIcon, by: 'version' },
        ] }} emptyContent={<EmptyState icon={<CalendarBlankIcon size={40}/>} title="بسته پایان دوره‌ای ثبت نشده است"/>}><THead><tr><TH>نسخه بسته</TH><TH>نسخه قفل سال</TH><TH>زمان ایجاد</TH><TH>تأیید</TH></tr></THead><tbody>{packages.data?.length ? packages.data.map(row => <TR key={row.version} statistics={{ groups: [row.approval ? 'approved' : 'pending'], ids: { version: String(row.period_version) } }} detail={`${path}/packages/${row.version}`}><TD><TableDataLink href={`${path}/packages/${row.version}`}>نسخه {digits(row.version)}</TableDataLink></TD><TD>{digits(row.period_version)}</TD><TD>{formatDateTime(row.created_at)}</TD><TD value={row.approval ? 'تأیید‌شده' : 'در انتظار تأیید'}><Badge tone={row.approval ? 'success' : 'neutral'}>{row.approval ? 'تأیید‌شده' : 'در انتظار تأیید'}</Badge></TD></TR>) : null}</tbody></Table>}<ClosePagination page={packagePage} setPage={setPackagePage} length={packages.data?.length ?? 0}/></Panel>
        </> }
      ]}/>
      <DialogPresence>{dialog === 'nextYear' && can('periods', 'create') && <CreatePeriodDialog
        companyId={id} currentYear={year + 1} onClose={() => setDialog(null)}
        onSaved={() => { setDialog(null); periods.reload(); readiness.reload(); }}
      />}</DialogPresence>
      <DialogPresence>{dialog === 'months' && <FiscalMonthsDialog companyId={id} period={period} onClose={() => { setDialog(null); months.reload(); readiness.reload(); }}/>}</DialogPresence>
      <DialogPresence>{dialog === 'lock' && <PeriodLockDialog companyId={id} period={period} isClosed={lockTarget} loading={periods.loading} reloadFailed={Boolean(periods.error)} onConflict={periods.reload} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); refresh(); }}/>}</DialogPresence>
      <DialogPresence>{dialog === 'history' && <Dialog open title="تاریخچه قفل سال" onClose={() => setDialog(null)}>{history.loading ? <SkeletonRows/> : history.error ? <ErrorState message={errorMessage(history.error)}/> : <PeriodEventList events={history.data ?? []} labels={{ created: 'تعریف دوره', closed: 'بستن دوره', reopened: 'بازگشایی دوره' }}/>}</Dialog>}</DialogPresence>
      <DialogPresence>{dialog === 'draft' && <DraftDialog year={year} onClose={() => setDialog(null)} onSaved={journal => router.push(`${journalPath}/${journal}`)}/>}</DialogPresence>
      <DialogPresence>{dialog === 'package' && <ConfirmDialog open title="ایجاد نسخه ثابت بسته پایان دوره" description={`سال ${digits(year)} · نسخه قفل ${digits(period.version)}. صورت‌های مالی و شواهد ثبت‌شده در این نسخه ثابت می‌شوند.`} confirmLabel="ایجاد بسته" onCancel={() => setDialog(null)} busy={packageForm.busy} error={packageForm.formError} onConfirm={createPackage}/>}</DialogPresence>
      <DialogPresence>{caseDialog && <CaseDialog year={year} selection={caseDialog} members={(members.data ?? []).filter(row => row.is_active).map(row => ({ value: row.membership_id, label: row.display_name }))} onClose={() => setCaseDialog(null)} onSaved={() => { setCaseDialog(null); cases.reload(); readiness.reload(); }}/>}</DialogPresence>
      <DialogPresence>{detailCheck && <Dialog open placement="end" title={`شواهد کنترل ${controlLabels[detailCheck.control]}`} onClose={() => setDetailCheck(null)}><div className="grid gap-3"><CloseChecksTable checks={[detailCheck]}/>{detailCheck.evidence_ids.length ? <ul className="grid gap-1 text-sm">{detailCheck.evidence_ids.map((value, index) => <li key={index}><bdi className="break-all">{value}</bdi></li>)}</ul> : <p className="text-sm text-muted">شناسه شواهد جداگانه‌ای در این کنترل ثبت نشده است.</p>}</div></Dialog>}</DialogPresence>
      <DialogPresence>{historyCase && <Dialog open title={`تاریخچه رسیدگی ${controlLabels[historyCase.control]}`} onClose={() => setHistoryCase(null)}>{caseHistory.loading ? <SkeletonRows/> : caseHistory.error ? <ErrorState message={errorMessage(caseHistory.error)}/> : <ol className="grid gap-3">{caseHistory.data?.map(event => <li key={event.version} className="border-b border-border pb-3"><Badge>{event.status === 'open' ? 'باز' : 'رسیدگی‌شده'}</Badge><p className="text-sm">{event.note}</p><p className="text-xs text-muted break-all">نسخه {digits(event.version)} · {ownerName(event.owner_membership_id)} · {formatDateTime(event.created_at)}</p></li>)}</ol>}</Dialog>}</DialogPresence>
    </>}
  </>;
}
function DraftDialog({ year, onClose, onSaved }: { year: number; onClose: () => void; onSaved: (journal: string) => void }) {
  const { company: { company_id: id } } = useCompany();
  const [reason, setReason] = useState(''), [key, setKey] = useState('');
  const form = useFormSubmit('fiscal-draft');
  async function save() { if (!reason.trim()) return form.reject({ reason: 'شرح اختتامیه را وارد کنید.' }); const request = key || crypto.randomUUID(); setKey(request); const result = await form.submit(() => closeApi.draft(id, year, reason.trim(), request)); if (result) onSaved(result.id); }
  return <Dialog open title="تهیه پیش‌نویس اختتامیه" onClose={() => { if (!form.busy) onClose(); }} footer={<Button busy={form.busy} onClick={save}>تهیه پیش‌نویس</Button>}><div className="grid gap-3"><p className="text-sm text-muted">مبنای دفتر کل و کنترل‌های پایان دوره توسط سرور ثبت می‌شود. پیش‌نویس برای بازبینی و تأیید نسخه در اسناد حسابداری باز خواهد شد.</p><ButtonLink className="justify-self-start" href={`/companies/${id}/treasury/exchange`}>بررسی تسعیر پایان سال</ButtonLink><TextAreaField id="fiscal-draft-reason" label="شرح و دلیل" required value={reason} maxLength={500} onChange={event => { setReason(event.target.value); setKey(''); }} error={form.fieldErrors.reason}/><FormMessage>{form.formError}</FormMessage></div></Dialog>;
}
function CaseDialog({ year, selection, members, onClose, onSaved }: { year: number; selection: { check: CloseCheck } | { row: CloseCase }; members: { value: string; label: string }[]; onClose: () => void; onSaved: () => void }) {
  const { company: { company_id: id } } = useCompany();
  const existing = 'row' in selection ? selection.row : null, check = 'check' in selection ? selection.check : null;
  const [owner, setOwner] = useState(existing?.current.owner_membership_id ?? ''), [status, setStatus] = useState(existing?.current.status ?? 'open'), [note, setNote] = useState('');
  const form = useFormSubmit('close-case');
  async function save() {
    const errors: Record<string, string> = {}; if (!owner) errors.owner_membership_id = 'مسئول را انتخاب کنید.'; if (!note.trim()) errors.note = 'شرح رسیدگی را وارد کنید.'; if (Object.keys(errors).length) return form.reject(errors);
    const result = await form.submit(() => existing ? closeApi.reviewCase(id, existing.id, { version: existing.current.version, owner_membership_id: owner, status, note }) : closeApi.createCase(id, year, { control: check!.control, evidence_key: check!.evidence_key!, owner_membership_id: owner, description: note })); if (result) onSaved();
  }
  return <Dialog open title={`${existing ? 'بازبینی پرونده' : 'تعیین مسئول'} · ${controlLabels[(existing?.control ?? check!.control)]}`} onClose={() => { if (!form.busy) onClose(); }} footer={<Button busy={form.busy} onClick={save}>ذخیره رسیدگی</Button>}><div className="grid gap-3"><SelectField id="close-case-owner_membership_id" label="مسئول رسیدگی" required placeholder="انتخاب عضو شرکت" options={members} value={owner} onChange={event => setOwner(event.target.value)} error={form.fieldErrors.owner_membership_id}/>{existing && <SelectField id="close-case-status" label="وضعیت" options={[{ value: 'open', label: 'باز' }, { value: 'resolved', label: 'رسیدگی‌شده' }]} value={status} onChange={event => setStatus(event.target.value as typeof status)}/>}<TextAreaField id="close-case-note" required label="شرح رسیدگی" maxLength={500} value={note} onChange={event => setNote(event.target.value)} error={form.fieldErrors.note ?? form.fieldErrors.description}/><FormMessage>{form.formError}</FormMessage></div></Dialog>;
}
