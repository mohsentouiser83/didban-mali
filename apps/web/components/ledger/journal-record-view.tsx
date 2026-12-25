'use client';

import { SectionTabs } from '@/components/ui/section-tabs';

import { NotebookIcon } from '@phosphor-icons/react/dist/csr/Notebook';
import { useRouter } from 'next/navigation';
import { useRef, useState } from 'react';

import { FinanceWorkAction } from '@/components/finance-work/work-case-form';
import { AutomationAction } from '@/components/finance-work/automation-form';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource, type Resource } from '@/hooks/use-resource';
import { isApiError } from '@/lib/api/client';
import type { DisplayUnit } from '@/lib/api/company';
import { closeApi, type CloseEvidence } from '@/lib/api/fiscal-close';
import { CloseChecksTable } from './fiscal-close-shared';
import { journalsApi, type Journal, type JournalLine } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { workbooksApi } from '@/lib/api/workbooks';
import { formatDate, formatDateTime, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, kindLabel, unitLabel } from '@/lib/journal-format';

import { JournalEditorView, JournalTotals } from './journal-editor-view';
import { JournalStatusBadge } from './journal-list-view';
import { AdjustmentEvidence } from './adjustment-evidence';
import { adjustmentLabels } from '@/lib/period-adjustment-labels';

function tradeJournalTitle(journal: Journal) {
  if (journal.purchase_cost_reclassification) return 'سند مرتبط اصلاح بهای خرید';
  if (journal.linked_purchase_cost) return 'اصلاح بهای خرید بین شعب';
  if (journal.purchase_transit_arrival) return 'تحویل کالای در راه';
  if (journal.promotional_inventory_issue) return 'خروج کالای تبلیغاتی';
  if (journal.branch_inventory_transfer) return 'انتقال موجودی بین شعب';
  if (journal.sales_invoice) return 'فاکتور فروش';
  if (journal.sales_dispatch) return 'حوالهٔ فروش';
  if (journal.purchase_invoice) return 'فاکتور خرید';
  return journal.purchase_receipt ? 'رسید خرید' : null;
}

export function JournalRecordView({ journalId, mode = 'read', initialVersion }: { journalId: string; mode?: 'read' | 'edit' | 'correct'; initialVersion?: number }) {
  const { company, can, access } = useCompany();
  const companyId = company.company_id;
  const resource = useResource(`journal:${companyId}:${journalId}`, (signal) => journalsApi.get(companyId, journalId, signal));
  const journal = resource.data;
  const closeEvidence = useResource(journal?.kind === 'closing' && access?.branch_scope === 'all' && can('periods', 'view') && can('payroll', 'view') && can('reports', 'view') && can('reconciliation', 'view') ? `closing-evidence:${companyId}:${journal.id}:${journal.version}` : null,
    signal => closeApi.evidence(companyId, journal!.fiscal_year, journal!.id, signal));
  if (!journal && resource.loading) return <Panel><SkeletonRows /></Panel>;
  if (!journal) return <Panel><ErrorState message={errorMessage(resource.error)} /></Panel>;
  const tradeDocument = Boolean(tradeJournalTitle(journal));

  if (mode === 'edit' && journal.status === 'draft' && !journal.opening_from_records && !(journal.kind === 'opening' && !journal.lines.length) && !journal.adjustment && !journal.source_id && !tradeDocument && !closeEvidence.loading && !closeEvidence.data && can('journals', 'edit')) {
    return <JournalEditorView journal={journal} correction={journal.kind === 'reversal'} />;
  }
  if (mode === 'correct' && journal.status === 'posted' && !tradeDocument && can('journals', 'create') && !journal.reversal_id) {
    return <JournalEditorView journal={journal} correction />;
  }
  return <JournalDetail current={journal} resource={resource} closeEvidence={closeEvidence} initialVersion={initialVersion} />;
}

function JournalDetail({ current, resource, closeEvidence, initialVersion }: { current: Journal; resource: Resource<Journal>; closeEvidence: Resource<CloseEvidence>; initialVersion?: number }) {
  const { company, can } = useCompany();
  const router = useRouter();
  const companyId = company.company_id;
  const companyPath = `/companies/${companyId}`;
  const path = `${companyPath}/journals`;
  const [selectedVersion, setVersion] = useState<number | undefined>(initialVersion);
  const [approval, setApproval] = useState<Journal>();
  const [stale, setStale] = useState(false);
  const templateRequest = useRef<string>(null);
  const toast = useToast();
  const submit = useFormSubmit('journal-post');
  const templateSubmit = useFormSubmit('journal-template');
  const version = selectedVersion === current.version ? undefined : selectedVersion;
  const history = useResource(version ? `journal:${companyId}:${current.id}:${version}` : null, (signal) =>
    journalsApi.version(companyId, current.id, version!, signal),
  );
  // The server lists only the versions this member may read (branch and confidential scope).
  const versions = useResource(current.version > 1 ? `journal:${companyId}:${current.id}:versions:${current.version}` : null,
    (signal) => journalsApi.versions(companyId, current.id, signal));
  const visible = version ? history.data : current;
  const tradeTitle = tradeJournalTitle(current);
  const tradeDocument = Boolean(tradeTitle);
  const canPost = !version && current.status === 'draft' && !tradeDocument && can('journals', 'approve') && can('journals', 'post');
  const links = [
    { id: current.reverses_id ?? current.replaces_id, label: 'سند اصلی' },
    { id: current.reversal_id, label: 'سند برگشتی' },
    { id: current.replacement_id, label: 'سند جایگزین' },
    { id: current.template_origin_id, label: 'سند الگو' },
  ].filter(({ id }) => id && id !== current.id);

  function closeApproval() {
    setApproval(undefined);
    submit.clearErrors();
    setStale(false);
  }

  async function post() {
    if (!approval) return;
    const saved = await submit.submit(async () => {
      try {
        return await journalsApi.post(companyId, approval);
      } catch (error) {
        if (isApiError(error) && error.code === 'conflict' && error.field === 'version') {
          setStale(true);
          resource.reload();
        }
        throw error;
      }
    });
    if (saved) {
      resource.setData(saved);
      closeApproval();
      toast.success('سند ثبت قطعی شد.');
    }
  }

  async function copyTemplate() {
    templateRequest.current ??= crypto.randomUUID();
    const saved = await templateSubmit.submit(() => journalsApi.copyAsTemplate(companyId, current.id, templateRequest.current!));
    if (saved) {
      toast.success('پیش‌نویس از روی سند الگو ساخته شد.');
      router.push(`${path}/${saved.id}${can('journals', 'edit') ? '/edit' : ''}`);
    }
  }

  return (
    <>
      <PageHeader icon={<NotebookIcon size={24} />} title="سند حسابداری"
        actions={<>
          {!version && current.status === 'draft' && !current.opening_from_records && !(current.kind === 'opening' && !current.lines.length) && !current.adjustment && !current.source_id && !tradeDocument && !closeEvidence.loading && !closeEvidence.data && can('journals', 'edit') ? (
            <ButtonLink href={`${path}/${current.id}/edit`}>ویرایش پیش‌نویس</ButtonLink>
          ) : null}
          {!version && current.status === 'posted' && !tradeDocument && can('journals', 'create') && !current.reversal_id && current.kind !== 'reversal' ? (
            <ButtonLink href={`${path}/${current.id}/correct`}>اصلاح سند</ButtonLink>
          ) : null}
          {!version && current.status === 'posted' && can('journals', 'create') && current.kind !== 'reversal' ? (
            <Button variant="secondary" busy={templateSubmit.busy} busyLabel="در حال ساخت" onClick={() => void copyTemplate()}>
              پیش‌نویس از روی این سند
            </Button>
          ) : null}
          {closeEvidence.data && <ButtonLink href={`${companyPath}/settings/periods/${current.fiscal_year}`}>پایان دوره</ButtonLink>}
          {!version && current.status === 'draft' && current.kind !== 'template' && <FinanceWorkAction source={{ kind: 'journal_draft', source_id: current.id }}/>}
          {!version && <AutomationAction context={{ kind: 'journal', journal: current }}/>}
          {canPost ? <Button onClick={() => setApproval(current)}>بازبینی و ثبت قطعی</Button> : null}
        </>} />
      <FormMessage>{templateSubmit.formError}</FormMessage>
      <Panel className="flex flex-col gap-4" aria-label="مشخصات و نسخه‌های سند">
        {visible ? (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <bdi dir="ltr" className="font-mono font-medium">{visible.number ?? visible.provisional_number}</bdi>
              <JournalStatusBadge status={visible.status} />
              <span className="text-sm text-muted">{tradeDocument ? tradeTitle : visible.adjustment ? adjustmentLabels[visible.adjustment.kind] : kindLabel[visible.kind]}</span>
            </div>
            <dl className="grid gap-3 text-sm sm:grid-cols-3">
              {visible.source_number && <div><dt className="text-muted">شماره سند مبنا</dt><dd><bdi dir="ltr">{visible.source_number}</bdi></dd></div>}
              <div><dt className="text-muted">تاریخ سند</dt><dd>{formatDate(visible.document_date)}</dd></div>
              <div><dt className="text-muted">سال مالی</dt><dd>{toPersianDigits(String(visible.fiscal_year))}</dd></div>
              {visible.posted_at ? <div><dt className="text-muted">زمان ثبت قطعی</dt><dd>{formatDateTime(visible.posted_at)}</dd></div> : null}
              {visible.prior_year_treatment ? (
                <div className="sm:col-span-3">
                  <dt className="text-muted">اثر درآمد و هزینهٔ سال قبل</dt>
                  <dd className="wrap-anywhere">
                    {visible.prior_year_treatment === 'prior_period_adjustments' ? 'تعدیلات سنواتی' : `سود و زیان سال جاری · ${visible.treatment_reason ?? ''}`}
                  </dd>
                </div>
              ) : null}
            </dl>
            {visible.adjustment&&<AdjustmentEvidence evidence={visible.adjustment}/>}
            {visible.description ? <p className="wrap-anywhere whitespace-pre-wrap text-sm">{visible.description}</p> : null}
            {tradeDocument && visible.status === 'draft' ? (
              <p className="text-sm text-muted">بازبینی و ثبت قطعی این سند از {tradeTitle} انجام می‌شود.</p>
            ) : null}
            {visible.source_kind && visible.source_id ? (
              <div>
                <ButtonLink href={workbooksApi.source(companyId, visible.source_kind, visible.source_id)} download prefetch={false}>
                  دریافت فایل اکسل مبدأ
                </ButtonLink>
              </div>
            ) : null}
          </>
        ) : null}
        {current.version > 1 ? (
          <div className="max-w-56">
            <SelectField id="journal-read-version" label="نسخهٔ سند" value={String(version ?? current.version)}
              options={(versions.data ?? [current.version]).map((value) => ({
                value: String(value),
                label: `${toPersianDigits(String(value))}${value === current.version ? ' · جاری' : ''}`,
              }))}
              onChange={(event) => setVersion(Number(event.target.value))} />
          </div>
        ) : <p className="text-sm text-muted">نسخهٔ ۱</p>}
        {links.length ? (
          <div className="flex flex-wrap gap-2">
            {links.map(({ id, label }) => <ButtonLink key={id} href={`${path}/${id}`}>{label}</ButtonLink>)}
          </div>
        ) : null}
      </Panel>
      {version && history.loading ? <Panel><SkeletonRows /></Panel> : null}
      {version && history.error ? <Panel><ErrorState message={errorMessage(history.error)} /></Panel> : null}
      <SectionTabs label="جزئیات سند" sections={[
        {value: 'lines', label: 'ردیف‌ها', content: visible ? (
        <>
          <JournalLinesPanel title="ردیف‌های سند" lines={visible.lines}
            debit={visible.total_debit_irr} credit={visible.total_credit_irr} unit={visible.display_unit}
            actions={can('journals','export') && <TableDownloadLinks path={`/api/companies/${companyId}/exports/journals/${visible.id}/lines`} query={new URLSearchParams({version:String(visible.version)})}/>}/>
          {visible.replacement ? <JournalLinesPanel title="ردیف‌های سند جایگزین"
            description={visible.replacement.description} lines={visible.replacement.lines}
            debit={visible.replacement.total_debit_irr} credit={visible.replacement.total_credit_irr} unit={visible.display_unit} /> : null}
        </>
      ) : null},
        {value: 'evidence', label: 'شواهد اختتامیه', content: closeEvidence.data && !version && <Panel className="grid gap-3"><PanelTitle>شواهد ثابت تطبیق اختتامیه</PanelTitle><p className="text-sm text-muted">تا {formatDate(closeEvidence.data.through_date)}</p><CloseChecksTable checks={closeEvidence.data.controls}/></Panel>}
      ]}/>
      <DialogPresence>{approval ? (
        <ConfirmDialog open
          title="تأیید نسخه و ثبت قطعی"
          description={<>
            <p>نسخهٔ {toPersianDigits(String(approval.version))} سند <bdi dir="ltr">{approval.provisional_number}</bdi></p>
            <p>{formatDate(approval.document_date)} · {kindLabel[approval.kind]}</p>
            {closeEvidence.data && <CloseChecksTable checks={closeEvidence.data.controls}/>}
            {approval.adjustment&&<AdjustmentEvidence evidence={approval.adjustment}/>}
            {approval.kind === 'opening' && !approval.lines.length ? <p>افتتاحیهٔ بدون مانده و بدون ردیف مالی</p> : null}
            <JournalTotals debit={approval.total_debit_irr} credit={approval.total_credit_irr} unit={approval.display_unit} />
            <JournalLinesTable lines={approval.lines} unit={approval.display_unit} caption="ردیف‌های نسخهٔ در حال تأیید" />
            {approval.replacement ? <JournalLinesTable lines={approval.replacement.lines} unit={approval.display_unit}
              caption="ردیف‌های سند جایگزین در حال تأیید" /> : null}
            {stale ? <FormMessage tone="warning">پنجره را ببندید و نسخه و وضعیت تازهٔ سند را بازبینی کنید.</FormMessage> : null}
          </>}
          confirmLabel="تأیید و ثبت قطعی"
          busy={submit.busy}
          confirmDisabled={stale}
          onCancel={closeApproval}
          onConfirm={() => void post()}
          error={submit.formError} />
      ) : null}</DialogPresence>
    </>
  );
}

function JournalLinesPanel({ title, description, lines, debit, credit, unit, actions }: {
  title: string; description?: string; lines: JournalLine[]; debit: string; credit: string; unit: DisplayUnit; actions?: React.ReactNode;
}) {
  return (
    <Panel aria-label={title} className="flex flex-col gap-3">
      <PanelTitle>{title}</PanelTitle>
      {description ? <p className="wrap-anywhere whitespace-pre-wrap text-sm">{description}</p> : null}
      <JournalLinesTable lines={lines} unit={unit} caption={title} actions={actions} />
      <JournalTotals debit={debit} credit={credit} unit={unit} />
    </Panel>
  );
}

function JournalLinesTable({ lines, unit, caption, actions }: { lines: JournalLine[]; unit: DisplayUnit; caption: string; actions?: React.ReactNode }) {
  return (
    <TableToolbarScope>
      <Table stickyFirstColumn caption={caption} searchScope="all" actions={actions}>
        <THead><tr><TH>حساب معین</TH><TH>بدهکار ({unitLabel[unit]})</TH><TH>بستانکار ({unitLabel[unit]})</TH><TH>شرح و تخصیص</TH></tr></THead>
        <tbody>
          {lines.map((line, index) => (
            <TR key={index}>
              <TD className="min-w-36"><span>{line.account_title}</span> <bdi className="font-mono text-xs text-muted">{line.account_code}</bdi></TD>
              <TD className="text-end">{line.side === 'debit' ? formatJournalAmount(line.amount_irr, unit) : '—'}</TD>
              <TD className="text-end">{line.side === 'credit' ? formatJournalAmount(line.amount_irr, unit) : '—'}</TD>
              <TD className="min-w-32 wrap-anywhere">
                <p>{line.description}</p>
                {[line.detail1_label, line.detail2_label, line.project_label, line.cost_center_label, line.sales_channel_label]
                  .filter(Boolean).map((label, labelIndex) => <p key={labelIndex} className="text-xs text-muted">{label}</p>)}
              </TD>
            </TR>
          ))}
        </tbody>
      </Table>
    </TableToolbarScope>
  );
}
