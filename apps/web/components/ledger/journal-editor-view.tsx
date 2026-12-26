'use client';

import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { AltArrowDownIcon as CaretDownIcon } from '@solar-icons/react/linear/alt-arrow-down';
import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';
import { NotebookBookmarkIcon as NotebookIcon } from '@solar-icons/react/bold-duotone/notebook-bookmark';
import { TrashBinTrashIcon as TrashIcon } from '@solar-icons/react/linear/trash-bin-trash';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useRef, useState, type FormEvent } from 'react';

import { AmountField } from '@/components/ui/amount-field';
import { FxRateFields } from '@/components/trade/fx-rate-fields';
import { Button, ButtonLink } from '@/components/ui/button';
import { CollapsibleContent } from '@/components/ui/collapsible-content';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { DocumentEntryFields, DocumentEntryLayout, DocumentEntryLines, DocumentEntryRow } from '@/components/ui/document-entry';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { VersionReview } from '@/components/ui/version-review';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useJournalEditor, type JournalEditor } from '@/hooks/use-journal-editor';
import { useJournalOptions } from '@/hooks/use-journal-options';
import type { ChartAccount } from '@/lib/api/chart';
import { isApiError } from '@/lib/api/client';
import type { DisplayUnit } from '@/lib/api/company';
import type { FiscalPeriod } from '@/lib/api/periods';
import { journalsApi, type Journal, type OpeningReview } from '@/lib/api/journals';
import { masterDataKind, type MasterKind, type MasterRecord } from '@/lib/api/master-data';
import { cn } from '@/lib/cn';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, journalTotals, kindLabel, unitLabel } from '@/lib/journal-format';

import { JournalBalance, JournalSummary } from './journal-summary';

type Props = {
  journal?: Journal;
  correction?: boolean;
  openingPeriod?: FiscalPeriod;
  embedded?: boolean;
  openingReview?: OpeningReview;
  openingReviewPending?: boolean;
};
type Options = NonNullable<ReturnType<typeof useJournalOptions>['data']>;
const treatmentOptions = [
  { value: '', label: 'تعدیلات سنواتی (پیش‌فرض)' },
  { value: 'current_profit_loss', label: 'سود و زیان سال جاری (اشتباه کم‌اهمیت)' },
];

export function JournalEditorView(props: Props) {
  const options = useJournalOptions();
  if (options.loading) return <Panel><SkeletonRows rows={6} /></Panel>;
  if (!options.data) return <Panel><ErrorState message={errorMessage(options.error)}
    action={<Button onClick={options.reload}>تلاش مجدد</Button>} /></Panel>;
  return <Editor {...props} options={options.data} />;
}

function Editor({
  journal, correction = false, openingPeriod, embedded, options, openingReview, openingReviewPending,
}: Props & { options: Options }) {
  const { company, access, can } = useCompany();
  const { data: periods } = useCompanyPeriod();
  const [showDescription, setShowDescription] = useState(false);
  const router = useRouter();
  const request = useRef<string>(null);
  const [baseVersion, setBaseVersion] = useState(journal?.version ?? 0);
  const [newer, setNewer] = useState<Journal>();
  const unit = options.displayUnit ?? journal?.display_unit ?? 'IRR';
  const base = `/companies/${company.company_id}/journals`;
  const sourcedRows = openingReview?.rows.filter(row => row.amount_irr !== '0') ?? [];
  const hasSources = sourcedRows.length > 0;
  const cannotSubmitOpening = Boolean(openingReviewPending || openingReview?.limited ||
    (hasSources && (!openingReview?.token || sourcedRows.some(row => row.issue))));
  const editor = useJournalEditor(journal, unit, correction, openingPeriod ? 'opening' : 'manual', openingPeriod?.start_date, hasSources);
  const sourcedAmounts = sourcedRows.map(row => ({
    account_id: '', side: row.side, unit: 'rial' as const, amount: row.amount_irr.replace(/^-/, ''),
    opening_branch_id: row.branch_id ?? '',
  }));
  const incomplete = editor.incompleteCount(options);
  const allOpeningLines = [...editor.lines, ...sourcedAmounts];
  const totals = hasSources ? journalTotals(allOpeningLines) : editor.totals;
  const branchBalances = hasSources ? [...new Set(allOpeningLines.map(line => line.opening_branch_id ?? ''))]
    .map(branch => ({
      branch,
      ...journalTotals(allOpeningLines.filter(line => (line.opening_branch_id ?? '') === branch)),
    })) : [];
  const branches = options.branches.map(({ id, code, name }) => ({ value: id, label: `${name} · ${code}` }));
  const branchRequired = access?.branch_scope === 'selected';
  if (!branchRequired) branches.unshift({ value: '', label: 'شعبه مرکزی' });
  if (editor.branch && !branches.some(({ value }) => value === editor.branch)) {
    branches.push({ value: editor.branch, label: 'شعبهٔ ثبت‌شده' });
  }

  for (const row of sourcedRows) {
    if (row.branch_id && !branches.some(option => option.value === row.branch_id)) {
      branches.push({ value: row.branch_id, label: row.branch_name ?? 'شعبهٔ ثبت‌شده' });
    }
  }

  const title = openingPeriod ? 'مانده‌های شروع کار' : correction
    ? (editor.editingCorrection ? 'ویرایش اصلاح سند' : 'اصلاح سند')
    : journal ? 'ویرایش پیش‌نویس سند' : `ثبت سند ${kindLabel[editor.kind]}`;
  const manual = !openingPeriod && !correction;
  const period = periods?.periods.find(row => editor.documentDate && row.start_date <= editor.documentDate && editor.documentDate <= row.end_date);
  const canChooseCurrency = can('currencies', 'view') && can('exchange_rates', 'view');
  const hasAmounts = editor.lines.some(line => line.amount || line.amount_currency);
  const needsDescription = !editor.description.trim() && editor.lines.some(line => !line.description?.trim());
  const back = openingPeriod ? `/companies/${company.company_id}/settings/periods` : journal ? `${base}/${journal.id}` : base;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (newer || cannotSubmitOpening) return;
    const values = editor.validate(options, branchRequired, periods?.periods);
    if (!values) return;
    if (branchBalances.some(branch => branch.difference !== '0')) {
      editor.reject({ lines: 'جمع بدهکار و بستانکار هر شعبه باید برابر باشد.' });
      return;
    }
    if (openingPeriod && totals.difference !== '0') {
      editor.reject({ lines: 'جمع مانده‌های بدهکار و بستانکار باید برابر باشد.' });
      return;
    }
    const saved = await editor.submit(async () => {
      request.current ??= crypto.randomUUID();
      const id = company.company_id;
      try {
        if (correction && journal) {
          const correctionBody = {
            document_date: values.document_date,
            reason: editor.reason.trim(),
            replacement: editor.withReplacement ? { description: values.description, lines: values.lines } : null,
            prior_year_treatment: editor.treatment || null,
            treatment_reason: editor.treatment ? editor.treatmentReason.trim() : null,
          };
          return await (editor.editingCorrection
            ? journalsApi.editCorrection(id, journal.id, { ...correctionBody, version: baseVersion })
            : journalsApi.correct(id, journal, { ...correctionBody, request_key: request.current }));
        }
        if (openingPeriod) {
          const { branch_id, description, lines } = values;
          return await journalsApi.createInitialOpening(id, openingPeriod.fiscal_year, {
            branch_id, description, lines, request_key: request.current,
            ...(hasSources && openingReview?.token ? {
              opening_inputs_token: openingReview.token,
              opening_line_branches: editor.lines.map(line => line.opening_branch_id || null),
            } : {}),
          });
        }
        return await (journal
          ? journalsApi.update(id, journal.id, { ...values, version: baseVersion })
          : journalsApi.create(id, { ...values, kind: 'manual', request_key: request.current }));
      } catch (error) {
        if (journal && (!correction || editor.editingCorrection) && isApiError(error) && error.field === 'version') {
          const latest = await journalsApi.get(id, journal.id).catch(() => undefined);
          if (latest) setNewer(latest);
        }
        throw error;
      }
    });
    if (saved) router.push(`${base}/${saved.id}`);
  }

  const documentFields = <>
    {!openingPeriod && (
      <TextField id="journal-document_date" label="تاریخ سند (شمسی)" icon={<CalendarBlankIcon size={18} />} calendar inputMode="text" required ltr
        value={editor.date} onChange={event => editor.changeDate(event.target.value)}
        error={editor.fieldErrors.document_date}
        hint={period?.is_closed ? 'دوره بسته است. فقط ذخیرهٔ پیش‌نویس مجاز است.' : undefined} />
    )}
    {!correction && !hasSources && (
      <SelectField id="journal-branch_id" label="شعبه" icon={<BuildingsIcon size={18} />} required={branchRequired}
        placeholder={branchRequired ? 'انتخاب شعبه' : undefined} value={editor.branch} options={branches}
        onChange={(event) => {
          editor.setBranch(event.target.value);
          editor.clearFieldErrors(['branch_id']);
        }} error={editor.fieldErrors.branch_id} />
    )}
    {correction ? (
      <div className="sm:col-span-2">
        <TextAreaField id="journal-reason" label="دلیل اصلاح" required maxLength={500}
          value={editor.reason} onChange={(event) => editor.setReason(event.target.value)} error={editor.fieldErrors.reason} />
        <SelectField id="journal-prior_year_treatment" label="اثر ردیف‌های درآمد و هزینهٔ سال قبل"
          value={editor.treatment} options={treatmentOptions} error={editor.fieldErrors.prior_year_treatment}
          aria-describedby="journal-treatment-help"
          onChange={(event) => editor.setTreatment(event.target.value === 'current_profit_loss' ? 'current_profit_loss' : '')} />
        <p id="journal-treatment-help" className="mb-3 text-xs leading-6 text-muted">
          فقط وقتی اثر دارد که تاریخ اصلاح در سال مالی بعد از سند اصلی باشد. در غیر این صورت گزینه را تغییر ندهید.
        </p>
        {editor.treatment === 'current_profit_loss' ? (
          <TextAreaField id="journal-treatment_reason" label="دلیل ثبت در سود و زیان سال جاری" required maxLength={500}
            value={editor.treatmentReason} onChange={(event) => editor.setTreatmentReason(event.target.value)}
            error={editor.fieldErrors.treatment_reason} />
        ) : null}
        {journal?.opening_from_records || journal?.currency_code
          ? <p className="text-sm text-muted">{journal.opening_from_records
            ? 'پس از ثبت سند برگشتی، پیش‌نویس جدید را از بخش افتتاحیه تهیه کنید.'
            : 'برای جایگزینی سند ارزی، پس از ثبت برگشت، سند ارزی جدیدی تهیه کنید.'}</p>
          : <CheckboxField id="journal-replacement" label="سند جایگزین هم ساخته شود" checked={editor.withReplacement}
            onChange={(event) => editor.setWithReplacement(event.target.checked)} />}
      </div>
    ) : null}
    {openingPeriod && <Button variant="ghost" className={cn("self-end justify-self-start px-2", hasSources && "col-span-full")} aria-expanded={showDescription || Boolean(editor.fieldErrors.description)}
      onClick={() => setShowDescription(!showDescription)}>شرح و مرجع سند{editor.description && ' · ثبت شده'}</Button>}
    {manual && canChooseCurrency && <FxRateFields prefix="journal" currency={editor.currency} rate={editor.rate}
      setCurrency={editor.setCurrency} setRate={editor.changeRate} date={editor.documentDate}
      fixedCurrency={hasAmounts} rateError={editor.fieldErrors.rate_version} inSummary />}
    {(!correction || editor.withReplacement) && (!openingPeriod || showDescription || editor.fieldErrors.description) && (
      <div className={cn('col-span-full min-w-0', manual && !canChooseCurrency && '@min-[42rem]:col-span-1')}>
        <TextAreaField id="journal-description" label={openingPeriod ? 'شرح و مرجع مانده‌های اولیه' : correction ? 'شرح سند جایگزین' : 'شرح سند و مرجع مدرک'} icon={<FileTextIcon size={18} />} rows={manual ? 1 : 3} className={manual ? 'py-2' : undefined} maxLength={500}
          hint={manual && needsDescription ? 'برای ثبت قطعی، شرح و مرجع مدرک را اینجا یا در همهٔ ردیف‌ها وارد کنید.' : undefined}
          placeholder={manual ? 'خرید لوازم اداری طبق فاکتور ۱۲۴' : undefined}
          value={editor.description} onChange={event => { editor.setDescription(event.target.value); editor.clearFieldErrors(['description']); }} error={editor.fieldErrors.description} />
      </div>
    )}
    {manual && !canChooseCurrency && editor.currency && <div className="col-span-full text-sm">
      {editor.currency} · {editor.rate?.rate_irr} ریال · {editor.rate?.source}
      <FormMessage>{editor.fieldErrors.rate_version}</FormMessage>
    </div>}
  </>;

  return <DocumentEntryLayout title={title} embedded={embedded} icon={<NotebookIcon size={24} />}
    back={embedded ? undefined : back}
    summaryLabel="خلاصهٔ سند" summary={manual && <JournalSummary {...totals} unit={unit} incomplete={incomplete} />}
    form={{
      id: 'journal-editor', onSubmit, busy: editor.busy,
      disabled: Boolean(newer) || cannotSubmitOpening,
      submitLabel: openingPeriod ? 'تهیه پیش‌نویس' : undefined,
    }}>
    {manual ? (
      <Panel aria-label="مشخصات سند" className="@container">
        <DocumentEntryFields className={cn('gap-3', canChooseCurrency && '@min-[33rem]:grid-cols-[10.5rem_minmax(0,1fr)_minmax(0,1fr)] @min-[42rem]:grid-cols-[10.5rem_minmax(0,1fr)_minmax(0,1fr)]')}>
          {documentFields}
        </DocumentEntryFields>
      </Panel>
    ) : (
      <Panel className={openingPeriod ? "grid grid-cols-[minmax(0,1fr)_auto] items-end gap-2" : "grid gap-4 sm:grid-cols-2"} aria-label="مشخصات سند">
        {documentFields}
      </Panel>
    )}
    {openingPeriod && <Panel className="flex flex-wrap items-center justify-between gap-2">
      <JournalTotals {...totals} unit={unit} compact />
      {incomplete > 0 && <span role="status" className="text-sm text-warning">{toPersianDigits(String(incomplete))} ردیف ناقص</span>}
    </Panel>}
    <FormMessage>{editor.formError}</FormMessage>
    {newer?.status === 'draft' ? (
      <VersionReview onAccept={() => {
        setBaseVersion(newer.version);
        setNewer(undefined);
        editor.clearErrors();
      }}>
        <p>نسخهٔ {toPersianDigits(String(newer.version))} · {formatDate(newer.document_date)}</p>
        <p className="wrap-anywhere">{newer.correction_reason ?? newer.description}</p>
        <ul className="max-h-44 max-w-full space-y-1 overflow-y-auto">
          {(newer.replacement?.lines ?? newer.lines).map((line, index) => (
            <li key={index} className="wrap-anywhere">
              <bdi>{line.account_code}</bdi> · {line.account_title} · {line.side === 'debit' ? 'بدهکار' : 'بستانکار'}
              {' '}{formatJournalAmount(line.amount_irr, unit)} {unitLabel[unit]}
            </li>
          ))}
        </ul>
      </VersionReview>
    ) : newer ? <FormMessage>نسخهٔ فعلی ثبت قطعی شده است. جزئیات سند را باز کنید.</FormMessage> : null}
    {!correction || editor.withReplacement ? (
      <DocumentEntryLines id="journal-lines" error={editor.fieldErrors.lines}
        title={openingPeriod ? hasSources ? 'مانده‌های تکمیلی' : 'مانده حساب‌ها' : `ردیف‌ها (${toPersianDigits(String(editor.lines.length))})`}
        add={{ label: openingPeriod ? 'افزودن مانده حساب' : 'افزودن ردیف', onClick: editor.addLine,
          disabled: editor.lines.length + sourcedRows.length >= 500 }}
        before={<>
          {!openingPeriod && <p id="journal-amount-hint" className="text-sm text-muted">
            <span className="text-danger" aria-hidden>* </span>مبلغ هر ردیف را فقط در یکی از دو ستون بدهکار یا بستانکار وارد کنید.
          </p>}
          {hasSources && <p className="text-sm text-muted">مانده‌های فرم‌ها در جمع سند لحاظ شده‌اند.</p>}
          {options.incomplete ? <FormMessage tone="warning">بعضی گزینه‌های حساب یا تفصیلی در دسترس نیستند.</FormMessage> : null}
          {options.accounts.length === 0 && !journal ? (
            <FormMessage tone="warning">
              {options.accountsAllowed ? 'ابتدا حساب‌های معین را در سرفصل حساب‌ها ایجاد کنید.' : 'برای انتخاب حساب معین به مجوز مشاهدهٔ سرفصل‌ها نیاز دارید.'}
              {can('chart_of_accounts', 'view') ? (
                <ButtonLink className="ms-2" href={`/companies/${company.company_id}/settings/chart-of-accounts`}>باز کردن سرفصل‌ها</ButtonLink>
              ) : null}
            </FormMessage>
          ) : null}
        </>} totals={<>
          {branchBalances.length > 1 && <ul className="space-y-1 text-sm">
            {branchBalances.map(({ branch, difference }) => <li key={branch} className={difference === '0' ? 'text-muted' : 'text-warning'}>
              {branches.find(option => option.value === branch)?.label ?? 'شعبهٔ ثبت‌شده'}
              {' · '}{difference === '0' ? 'تراز' : `اختلاف ${formatJournalAmount(difference, unit)} ${unitLabel[unit]}`}
            </li>)}
          </ul>}
          {correction && <JournalBalance {...totals} unit={unit} />}
        </>}>
        {editor.lines.map((line, index) => (
          <JournalLineFields key={line.key} line={line} index={index} editor={editor} options={options} journal={journal} opening={Boolean(openingPeriod)} branchChoices={hasSources ? branches : undefined} />
        ))}
      </DocumentEntryLines>
    ) : null}
  </DocumentEntryLayout>;
}

function recordOptions(items: MasterRecord[], code: string | null | undefined, branch: string) {
  const options = items.filter((item) => !item.branch_id || item.branch_id === branch)
    .map(({ id, name }) => ({ value: id, label: name }));
  if (code && !options.some(({ value }) => value === code)) options.push({ value: code, label: 'مقدار ثبت‌شده' });
  return [{ value: '', label: 'تخصیص داده نشده' }, ...options];
}

function JournalLineFields({ line, index, editor, options, journal, opening, branchChoices }: {
  line: JournalEditor['lines'][number];
  index: number;
  editor: JournalEditor;
  options: Options;
  journal?: Journal;
  opening: boolean;
  branchChoices?: { value: string; label: string }[];
}) {
  const [expanded, setExpanded] = useState(false);
  const prefix = `lines.${line.key}`;
  const errors = editor.fieldErrors;
  const account = options.accountById.get(line.account_id);
  const change = (values: Partial<typeof line>) => editor.changeLine(line.key, values);
  const number = toPersianDigits(String(index + 1));
  const lineLabel = opening ? 'مانده' : 'ردیف';
  const lineBranch = branchChoices ? line.opening_branch_id ?? '' : editor.branch;
  const accounts = options.accounts.map((item) => ({ value: item.id, label: `${item.code} · ${item.title}` }));
  if (line.account_id && !account) {
    const historical = [...journal?.lines ?? [], ...journal?.replacement?.lines ?? []].find(({ account_id }) => account_id === line.account_id);
    accounts.push({
      value: line.account_id,
      label: historical ? `${historical.account_code} · ${historical.account_title}` : 'حساب ثبت‌شده',
    });
  }

  const dimensions: { kind: MasterKind; field: 'project_id' | 'cost_center_id' | 'sales_channel_id' }[] = [
    { kind: 'project', field: 'project_id' }, { kind: 'cost_center', field: 'cost_center_id' },
    { kind: 'sales_channel', field: 'sales_channel_id' },
  ];

  function detail(field: 'detail1_id' | 'detail2_id', position: ChartAccount['detail1'] | undefined, label: string) {
    if (!position && !line[field]) return null;
    const type = position?.type;
    const records = type === 'any'
      ? (['counterparty', 'bank_account', 'cash_box', 'employee'] as const).flatMap((kind) =>
          (options.records[kind] ?? []).map((record) => ({
            ...record, name: `${masterDataKind[kind].label} · ${record.code} — ${record.name}`,
          })),
        )
      : type ? options.records[type] ?? [] : [];
    return (
      <SelectField id={`journal-${prefix}.${field}`} label={type && type !== 'any' ? `${label} · ${masterDataKind[type].label}` : label}
        required={position?.required} value={line[field] ?? ''} error={errors[`${prefix}.${field}`]}
        options={recordOptions(records, line[field], lineBranch)}
        onChange={(event) => change({ [field]: event.target.value })} />
    );
  }

  const detailError = Object.keys(errors).some(key =>
    key.startsWith(`${prefix}.`) && !['account_id', 'amount'].includes(key.slice(prefix.length + 1)) &&
    !(account?.detail1?.required && key.endsWith('.detail1_id')) && !(account?.detail2?.required && key.endsWith('.detail2_id')));
  const showDetails = expanded || detailError;
  const hasDetail = (!account?.detail1?.required && line.detail1_id) || (!account?.detail2?.required && line.detail2_id) || line.project_id || line.cost_center_id ||
    line.sales_channel_id || line.description || line.opening_branch_id;
  function sideField(id: string) {
    return (
        <SelectField id={id} label={opening ? "ماهیت مانده" : "طرف حسابداری"} value={line.side}
          options={[{ value: 'debit', label: 'بدهکار' }, { value: 'credit', label: 'بستانکار' }]}
          onChange={(event) => change({ side: event.target.value === 'credit' ? 'credit' : 'debit' })} />
    );
  }
  const amountUnit = editor.currency || (line.unit === 'toman' ? 'تومان' : 'ریال');
  const amountValue = editor.currency ? line.amount_currency ?? '' : line.amount;
  const remove = (editor.kind === 'opening' || editor.lines.length > 2) && (
    <Button className="self-end justify-self-end px-0 text-danger" variant="ghost" icon={<TrashIcon size={17} aria-hidden />}
      aria-label={`حذف ${lineLabel} ${number}`} onClick={() => editor.removeLine(line.key)} />
  );

  return (
    <DocumentEntryRow label={`${lineLabel} ${number}`} describedBy={opening ? undefined : 'journal-amount-hint'}
      className="@min-[42rem]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_7rem_2.75rem">
      <div className="col-span-full min-w-0 @min-[42rem]:col-span-1">
        <SelectField id={`journal-${prefix}.account_id`} label={opening ? "حساب معین" : `حساب معین · ${number}`} icon={opening ? undefined : <BankIcon size={18} />} placeholder="انتخاب حساب معین" required
          value={line.account_id} options={accounts} error={errors[`${prefix}.account_id`]}
          onChange={(event) => {
            const selected = options.accountById.get(event.target.value);
            const balance = selected?.normal_balance;
            change({ account_id: event.target.value, detail1_id: null, detail2_id: null,
              ...(opening && !line.amount && (balance === 'debit' || balance === 'credit') ? { side: balance } : {}) });
          }} />
      </div>
      {opening && <div className="@min-[42rem]:hidden">{sideField(`journal-${prefix}.side`)}</div>}
      {(['debit', 'credit'] as const).map(side => {
        const active = line.side === side;
        const label = side === 'debit' ? 'بدهکار' : 'بستانکار';
        return <div key={side} className={cn('min-w-0', opening && !active && 'hidden @min-[42rem]:block')}>
          <AmountField id={`journal-${prefix}.${active ? 'amount' : 'other-amount'}`} label={`${label} (${amountUnit})`}
            required={active && (opening || Boolean(amountValue))} disabled={!active && Boolean(amountValue)} value={active ? amountValue : ''}
            className={cn('tabular-nums', !opening && (side === 'debit' ? 'text-analytical' : 'text-primary'))}
            error={active ? errors[`${prefix}.amount`] : undefined}
            hint={active && editor.currency && line.amount ? `${formatJournalAmount(line.amount, 'IRR')} ریال` : undefined}
            onValueChange={amount => change(editor.currency ? { amount_currency: amount, side } : { amount, side })} />
        </div>;
      })}
      <Button variant="ghost" className="self-end justify-self-start px-2"
        aria-expanded={showDetails} aria-controls={`journal-${prefix}.details`} aria-label={`جزئیات ردیف ${number}`} onClick={() => setExpanded(!showDetails)}
        icon={!opening && <CaretDownIcon size={16} aria-hidden className={cn("motion-control motion-safe:transition-transform", showDetails && "rotate-180")} />}>
        {hasDetail ? 'جزئیات ردیف •' : 'جزئیات ردیف'}
      </Button>
      {remove}
      {(account?.detail1?.required || account?.detail2?.required) && <div className="col-span-full grid gap-2 sm:grid-cols-2 motion-safe:animate-content-reveal">
        {account.detail1?.required && detail('detail1_id', account.detail1, 'تفصیلی اول')}
        {account.detail2?.required && detail('detail2_id', account.detail2, 'تفصیلی دوم')}
      </div>}
      <CollapsibleContent id={`journal-${prefix}.details`} expanded={showDetails} className="col-span-full">
        <div className="grid grid-cols-1 gap-2 rounded-control border border-border bg-surface p-2 sm:grid-cols-2 @min-[42rem]:grid-cols-3 @min-[58rem]:grid-cols-4">
          {opening && <div className="hidden @min-[42rem]:block">{sideField(`journal-${prefix}.desktop-side`)}</div>}
          {!editor.currency && <SelectField id={`journal-${prefix}.unit`} label="واحد مبلغ" value={line.unit}
            options={[{ value: 'rial', label: 'ریال' }, { value: 'toman', label: 'تومان' }]}
            onChange={(event) => change({ unit: event.target.value === 'toman' ? 'toman' : 'rial' })} />}
          {branchChoices && branchChoices.length > 1 ? <SelectField
            id={`journal-${prefix}.branch`} label="شعبه" options={branchChoices} value={lineBranch}
            onChange={event => change({
              opening_branch_id: event.target.value,
              detail1_id: null, detail2_id: null, project_id: null, cost_center_id: null, sales_channel_id: null,
            })}
          /> : null}
          {!account?.detail1?.required && detail('detail1_id', account?.detail1, 'تفصیلی اول')}
          {!account?.detail2?.required && detail('detail2_id', account?.detail2, 'تفصیلی دوم')}
          {dimensions.map(({ kind, field }) => options.records[kind]?.length || line[field] ? (
            <SelectField key={kind} id={`journal-${prefix}.${field}`} label={masterDataKind[kind].label}
              value={line[field] ?? ''} options={recordOptions(options.records[kind] ?? [], line[field], lineBranch)}
              error={errors[`${prefix}.${field}`]} onChange={(event) => change({ [field]: event.target.value })} />
          ) : null)}
          <div className="col-span-full min-w-0 @min-[42rem]:col-span-1">
            <TextField id={`journal-${prefix}.description`} label={opening ? "شرح مانده" : "شرح ردیف"} maxLength={500}
              value={line.description ?? ''} onChange={(event) => change({ description: event.target.value })}
              error={errors[`${prefix}.description`]} />
          </div>
        </div>
      </CollapsibleContent>
    </DocumentEntryRow>
  );
}

export function JournalTotals({ debit, credit, difference, unit, compact = false }: { debit: string; credit: string; difference?: string; unit: DisplayUnit; compact?: boolean }) {
  return (
    <dl className={cn("grid gap-3 rounded-control border border-border bg-surface p-3 text-sm sm:grid-cols-3", compact && "grid-cols-3 gap-2 p-2 text-xs @min-[42rem]:text-sm")}>
      <div>
        <dt className="text-muted">{compact ? "بدهکار" : "جمع بدهکار"} ({unitLabel[unit]})</dt>
        <dd className="mt-1 break-all font-medium tabular-nums">{formatJournalAmount(debit, unit)}</dd>
      </div>
      <div>
        <dt className="text-muted">{compact ? "بستانکار" : "جمع بستانکار"} ({unitLabel[unit]})</dt>
        <dd className="mt-1 break-all font-medium tabular-nums">{formatJournalAmount(credit, unit)}</dd>
      </div>
      {difference ? (
        <div>
          <dt className="text-muted">اختلاف ({unitLabel[unit]})</dt>
          <dd className={`mt-1 break-all font-medium tabular-nums ${difference === '0' ? '' : 'text-danger'}`}>
            {formatJournalAmount(difference, unit)}
          </dd>
        </div>
      ) : null}
    </dl>
  );
}
