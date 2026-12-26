'use client';
import { DocumentsIcon as FilesIcon } from '@solar-icons/react/line-duotone/documents';
import { ClipboardPenIcon as NotePencilIcon } from '@solar-icons/react/line-duotone/clipboard-pen';
import { LayersIcon as StackIcon } from '@solar-icons/react/line-duotone/layers';
import { BoltIcon as LightningIcon } from '@solar-icons/react/line-duotone/bolt';
import { CopyIcon } from '@solar-icons/react/line-duotone/copy';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { ClipboardTextIcon } from '@solar-icons/react/line-duotone/clipboard-text';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { NotebookBookmarkIcon as NotebookIcon } from '@solar-icons/react/bold-duotone/notebook-bookmark';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useRef, useState } from 'react';

import { FinanceWorkAction } from '@/components/finance-work/work-case-form';
import { AutomationAction } from '@/components/finance-work/automation-form';
import { Button, ButtonLink } from '@/components/ui/button';
import { DetailActions } from '@/components/ui/detail';
import { DialogPresence, ConfirmDialog } from '@/components/ui/dialog';
import { DetailField, FormMessage } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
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
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, kindLabel, unitLabel } from '@/lib/journal-format';

import { JournalDocument } from './journal-document';
import { JournalEditorView, JournalTotals } from './journal-editor-view';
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
      <PageHeader icon={<NotebookIcon size={24} />} title="سند حسابداری" actions={!version && <>
        {canPost && <Button className="max-sm:w-full" icon={<CheckCircleIcon size={18} aria-hidden />}
          onClick={() => setApproval(current)}>بازبینی و ثبت قطعی</Button>}
        {current.status === 'draft' && !current.opening_from_records && !(current.kind === 'opening' && !current.lines.length) && !current.adjustment && !current.source_id && !tradeDocument && !closeEvidence.loading && !closeEvidence.data && can('journals', 'edit') && (
          <ButtonLink href={`${path}/${current.id}/edit`} variant={canPost ? 'soft' : 'primary'}
            icon={<PencilSimpleIcon size={18} aria-hidden />}>ویرایش پیش‌نویس</ButtonLink>
        )}
        {current.status === 'posted' && can('journals', 'create') && current.kind !== 'reversal' && <>
          {!tradeDocument && !current.reversal_id && <ButtonLink href={`${path}/${current.id}/correct`}
            variant="primary" className="max-sm:w-full" icon={<NotePencilIcon size={18} aria-hidden />}>اصلاح سند</ButtonLink>}
          {!current.currency_code && <Button variant="soft" icon={<CopyIcon size={18} aria-hidden />} busy={templateSubmit.busy}
            busyLabel="در حال ساخت" onClick={() => void copyTemplate()}>ساخت پیش‌نویس</Button>}
        </>}
      </>} />
      <div className="grid min-w-0 gap-4 max-sm:pb-16">
        {current.version > 1 ? (
          <div className="max-w-56">
            <SelectField id="journal-read-version" label="نسخهٔ سند" icon={<FilesIcon size={18} />} value={String(version ?? current.version)}
              options={(versions.data ?? [current.version]).map((value) => ({
                value: String(value),
                label: `${toPersianDigits(String(value))}${value === current.version ? ' · جاری' : ''}`,
              }))}
              onChange={(event) => setVersion(Number(event.target.value))} />
          </div>
        ) : null}
        {links.length ? (
          <div className="flex flex-wrap gap-2">
            {links.map(({ id, label }) => <ButtonLink key={id} href={`${path}/${id}`}>{label}</ButtonLink>)}
          </div>
        ) : null}
        {version && history.loading && <SkeletonRows />}
        {version && history.error ? <ErrorState message={errorMessage(history.error)} /> : null}
        {visible && <JournalDocument
          journal={visible}
          typeLabel={tradeTitle ?? (visible.adjustment ? adjustmentLabels[visible.adjustment.kind] : kindLabel[visible.kind])}
          details={<>
            {visible.prior_year_treatment && <dl>
              <DetailField label="اثر درآمد و هزینهٔ سال قبل" icon={<StackIcon size={18} />}>
                {visible.prior_year_treatment === 'prior_period_adjustments' ? 'تعدیلات سنواتی' : `سود و زیان سال جاری · ${visible.treatment_reason ?? ''}`}
              </DetailField>
            </dl>}
            {visible.adjustment && <AdjustmentEvidence evidence={visible.adjustment} />}
            {visible.source_kind && visible.source_id && (
              <ButtonLink href={workbooksApi.source(companyId, visible.source_kind, visible.source_id)} download prefetch={false}>
                دریافت فایل اکسل مبدأ
              </ButtonLink>
            )}
          </>}
          evidence={closeEvidence.data && !version && (
            <div className="grid gap-3">
              <PanelTitle>شواهد ثابت تطبیق اختتامیه</PanelTitle>
              <p className="text-sm text-muted">تا {formatDate(closeEvidence.data.through_date)}</p>
              <CloseChecksTable checks={closeEvidence.data.controls} />
            </div>
          )}
        />}
        {tradeDocument && visible?.status === 'draft' && (
          <p className="text-sm text-muted">بازبینی و ثبت قطعی این سند از {tradeTitle} انجام می‌شود.</p>
        )}
        {!version && <>
          <FormMessage>{templateSubmit.formError}</FormMessage>
          <DetailActions>
            {closeEvidence.data && <ButtonLink variant="ghost" href={`${companyPath}/settings/periods/${current.fiscal_year}`}>پایان دوره</ButtonLink>}
            {current.status === 'draft' && current.kind !== 'template' && <FinanceWorkAction
              source={{ kind: 'journal_draft', source_id: current.id }} variant="soft" icon={<ClipboardTextIcon size={18} aria-hidden />} />}
            <div className="ms-auto flex flex-wrap gap-2 empty:hidden">
              <AutomationAction context={{ kind: 'journal', journal: current }} variant="ghost" icon={<LightningIcon size={18} aria-hidden />} />
            </div>
          </DetailActions>
        </>}
      </div>
      <DialogPresence>{approval ? (
        <ConfirmDialog open
          title="تأیید نسخه و ثبت قطعی"
          description={<>
            <p>نسخهٔ {toPersianDigits(String(approval.version))} سند <bdi dir="ltr">{approval.provisional_number}</bdi></p>
            <p>{formatDate(approval.document_date)} · {kindLabel[approval.kind]}</p>
            {approval.currency_code && approval.rate_irr && approval.rate_effective_date && <p className="wrap-anywhere">
              {approval.currency_code} · {formatJournalAmount(approval.rate_irr, 'IRR')} ریال · {formatDate(approval.rate_effective_date)}
              {' · '}نسخهٔ {toPersianDigits(String(approval.rate_version))} · {approval.rate_source}
            </p>}
            {approval.description && <p className="whitespace-pre-wrap wrap-anywhere">{approval.description}</p>}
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

function JournalLinesTable({ lines, unit, caption }: { lines: JournalLine[]; unit: DisplayUnit; caption: string }) {
  return (
    <TableToolbarScope>
      <Table stickyFirstColumn caption={caption} searchScope="all">
        <THead><tr><TH>حساب معین</TH><TH>بدهکار ({unitLabel[unit]})</TH><TH>بستانکار ({unitLabel[unit]})</TH><TH>شرح و تخصیص</TH></tr></THead>
        <tbody>
          {lines.map((line, index) => (
            <TR key={index}>
              <TD className="min-w-36"><span>{line.account_title}</span> <bdi className="font-mono text-xs text-muted">{line.account_code}</bdi></TD>
              <TD className="text-end">{line.side === 'debit' ? formatJournalAmount(line.amount_irr, unit) : '—'}</TD>
              <TD className="text-end">{line.side === 'credit' ? formatJournalAmount(line.amount_irr, unit) : '—'}</TD>
              <TD className="min-w-32 wrap-anywhere">
                {line.amount_currency && <p><bdi>{formatJournalAmount(line.amount_currency, 'IRR')} {line.currency_code}</bdi></p>}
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
