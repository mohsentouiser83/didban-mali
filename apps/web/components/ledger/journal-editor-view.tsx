'use client';

import { NotebookIcon } from '@phosphor-icons/react/dist/csr/Notebook';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { TrashIcon } from '@phosphor-icons/react/dist/csr/Trash';
import { useRouter } from 'next/navigation';
import { useRef, useState, type FormEvent } from 'react';

import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { VersionReview } from '@/components/ui/version-review';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useJournalEditor, type JournalEditor } from '@/hooks/use-journal-editor';
import { useJournalOptions } from '@/hooks/use-journal-options';
import { usePeriodAdjustment } from '@/hooks/use-period-adjustment';
import { adjustmentLabels, PeriodAdjustmentFields } from './period-adjustment-fields';
import type { ChartAccount } from '@/lib/api/chart';
import { isApiError } from '@/lib/api/client';
import type { DisplayUnit } from '@/lib/api/company';
import type { FiscalPeriod } from '@/lib/api/periods';
import { journalsApi, periodAdjustmentsApi, type Journal } from '@/lib/api/journals';
import { masterDataKind, type MasterKind, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, kindLabel, unitLabel } from '@/lib/journal-format';

type Props = { journal?: Journal; correction?: boolean; adjustment?: boolean; openingPeriod?: FiscalPeriod; adjustmentKind?: import("@/lib/api/journals").PeriodAdjustmentKind };
type Options = NonNullable<ReturnType<typeof useJournalOptions>['data']>;
const treatmentOptions = [
  { value: '', label: 'تعدیلات سنواتی (پیش‌فرض)' },
  { value: 'current_profit_loss', label: 'سود و زیان سال جاری (اشتباه کم‌اهمیت)' },
];

export function JournalEditorView(props: Props) {
  const options = useJournalOptions();
  if (options.loading) return <Panel><SkeletonRows rows={6} /></Panel>;
  if (!options.data) return <Panel><ErrorState message={errorMessage(options.error)} /></Panel>;
  return <Editor {...props} options={options.data} />;
}

function Editor({ journal, correction = false, adjustment = false, adjustmentKind, openingPeriod, options }: Props & { options: Options }) {
  const { company, access, can } = useCompany();
  const router = useRouter();
  const request = useRef<string>(null);
  const [baseVersion, setBaseVersion] = useState(journal?.version ?? 0);
  const [newer, setNewer] = useState<Journal>();
  const unit = options.displayUnit ?? journal?.display_unit ?? 'IRR';
  const base = `/companies/${company.company_id}/journals`;
  const editor = useJournalEditor(journal, unit, correction, openingPeriod ? 'opening' : 'manual', openingPeriod?.start_date);
  const adjusting = !correction && (adjustment || !!journal?.adjustment);
  const adjustmentEditor = usePeriodAdjustment(adjusting,journal?.adjustment,editor.branch,adjustmentKind);
  const branches = options.branches.map(({ id, code, name }) => ({ value: id, label: `${name} · ${code}` }));
  const branchRequired = access?.branch_scope === 'selected';
  if (!branchRequired) branches.unshift({ value: '', label: 'بدون تخصیص شعبه' });
  if (editor.branch && !branches.some(({ value }) => value === editor.branch)) {
    branches.push({ value: editor.branch, label: 'شعبهٔ ثبت‌شده' });
  }

  const title = openingPeriod ? 'مانده‌های افتتاحیه اولیه' : correction
    ? (editor.editingCorrection ? 'ویرایش اصلاح سند' : 'اصلاح سند')
    : adjusting ? (journal?'ویرایش تعدیل دوره':adjustmentLabels[adjustmentEditor.kind]) : journal ? 'ویرایش پیش‌نویس سند' : `ثبت سند ${kindLabel[editor.kind]}`;
  const back = openingPeriod ? `/companies/${company.company_id}/settings/periods` : journal ? `${base}/${journal.id}` : adjusting ? `/companies/${company.company_id}/journals/adjustments` : base;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (newer) return;
    const values = editor.validate(options.accounts, branchRequired);
    if (!values) return;
    if (openingPeriod && editor.totals.difference !== '0') {
      editor.reject({ lines: 'جمع مانده‌های بدهکار و بستانکار باید برابر باشد.' });
      return;
    }
    const reviewed = adjusting ? adjustmentEditor.validate(values.document_date) : null;
    if (reviewed && !reviewed.value) { editor.reject(reviewed.errors); return; }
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
        if (reviewed?.value) return await (journal ? periodAdjustmentsApi.update(id,journal.id,{...values,version:baseVersion,adjustment:reviewed.value}) : periodAdjustmentsApi.create(id,{...values,adjustment:reviewed.value}));
        if (openingPeriod) {
          const { branch_id, description, lines } = values;
          return await journalsApi.createInitialOpening(id, openingPeriod.fiscal_year, {
            branch_id, description, lines, request_key: request.current,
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

  return (
    <>
      <PageHeader icon={<NotebookIcon size={24} weight="duotone" />} title={title}
        actions={<>
          {openingPeriod && can('journals', 'import') && <WorkbookImportButton
            kind="opening-balances" title="ورود مانده‌های افتتاحیه از اکسل" label="ورود از اکسل" showLabel
            onConfirmed={item => { const effect = item.effects.find(row => row.resource === 'journal'); if (effect) router.push(`${base}/${effect.id}`); }}
            renderResult={item => item.effects.map(effect => <ButtonLink key={effect.id} href={`${base}/${effect.id}`}>مشاهدهٔ پیش‌نویس سند افتتاحیه</ButtonLink>)}
          />}
          <ButtonLink href={back}>بازگشت</ButtonLink>
        </>} />
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-5">
        <Panel className="grid gap-4 sm:grid-cols-2" aria-label="مشخصات سند">
          {openingPeriod ? <div className="grid gap-1">
            <span className="text-sm text-muted">تاریخ افتتاحیه</span>
            <p className="font-medium tabular-nums">{formatDate(openingPeriod.start_date)}</p>
          </div> : <TextField id="journal-document_date" label="تاریخ سند (شمسی)" calendar inputMode="text" required ltr
            value={editor.date} onChange={(event) => editor.setDate(event.target.value)} error={editor.fieldErrors.document_date} />}
          {!correction ? (
            <SelectField id="journal-branch_id" label="شعبه" required={branchRequired} disabled={adjusting&&!!journal}
              placeholder={branchRequired ? 'انتخاب شعبه' : undefined} value={editor.branch} options={branches}
              onChange={(event) => editor.setBranch(event.target.value)} error={editor.fieldErrors.branch_id} />
          ) : null}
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
              <CheckboxField id="journal-replacement" label="سند جایگزین هم ساخته شود" checked={editor.withReplacement}
                onChange={(event) => editor.setWithReplacement(event.target.checked)} />
            </div>
          ) : null}
          {!correction || editor.withReplacement ? (
            <div className="sm:col-span-2">
              <TextAreaField id="journal-description" label={openingPeriod ? 'شرح و مرجع مانده‌های اولیه' : correction ? 'شرح سند جایگزین' : 'شرح سند'} maxLength={500}
                value={editor.description} onChange={(event) => editor.setDescription(event.target.value)}
                error={editor.fieldErrors.description} />
            </div>
          ) : null}
        </Panel>
        {adjusting && <PeriodAdjustmentFields editor={adjustmentEditor} errors={editor.fieldErrors} editing={!!journal}/>}
        {!correction || editor.withReplacement ? (
          <Panel id="journal-lines" tabIndex={-1} aria-describedby={editor.fieldErrors.lines ? "journal-lines-error" : undefined} className="flex flex-col gap-4" aria-labelledby="journal-lines-title">
            <PanelTitle id="journal-lines-title">{openingPeriod ? 'مانده حساب‌ها' : 'ردیف‌ها'}</PanelTitle>
            {openingPeriod && <p className="text-sm text-muted">مانده‌های ابتدای سال یا سیستم قبلی را وارد کنید. پس از تراز مانده‌ها، سند افتتاحیه برای تأیید ساخته می‌شود.</p>}
            {options.incomplete ? <FormMessage tone="warning">بعضی گزینه‌های حساب یا تفصیلی در دسترس نیستند.</FormMessage> : null}
            {options.accounts.length === 0 && !journal ? (
              <FormMessage tone="warning">
                {options.accountsAllowed ? 'ابتدا حساب‌های معین را در سرفصل حساب‌ها ایجاد کنید.' : 'برای انتخاب حساب معین به مجوز مشاهدهٔ سرفصل‌ها نیاز دارید.'}
                {can('chart_of_accounts', 'view') ? (
                  <ButtonLink className="ms-2" href={`/companies/${company.company_id}/settings/chart-of-accounts`}>باز کردن سرفصل‌ها</ButtonLink>
                ) : null}
              </FormMessage>
            ) : null}
            <ol className="flex flex-col gap-3">
              {editor.lines.map((line, index) => (
                <JournalLineFields key={line.key} line={line} index={index} editor={editor} options={options} journal={journal} opening={Boolean(openingPeriod)} />
              ))}
            </ol>
            <Button className="self-start" variant="secondary" icon={<PlusIcon aria-hidden size={18} />}
              onClick={editor.addLine} disabled={editor.lines.length >= 500}>{openingPeriod ? 'افزودن مانده حساب' : 'افزودن ردیف'}</Button>
            <div id="journal-lines-error"><FormMessage>{editor.fieldErrors.lines}</FormMessage></div>
            <JournalTotals debit={editor.totals.debit} credit={editor.totals.credit} difference={editor.totals.difference} unit={unit} />
          </Panel>
        ) : null}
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
        <div className="flex flex-wrap justify-end gap-2">
          <ButtonLink href={back}>انصراف</ButtonLink>
          <Button type="submit" busy={editor.busy} disabled={Boolean(newer)} busyLabel="در حال ذخیره">{openingPeriod ? 'تولید پیش‌نویس افتتاحیه' : 'ذخیرهٔ پیش‌نویس'}</Button>
        </div>
      </form>
    </>
  );
}

function recordOptions(items: MasterRecord[], code: string | null | undefined, branch: string) {
  const options = items.filter((item) => !item.branch_id || item.branch_id === branch)
    .map(({ id, name }) => ({ value: id, label: name }));
  if (code && !options.some(({ value }) => value === code)) options.push({ value: code, label: 'مقدار ثبت‌شده' });
  return [{ value: '', label: 'تخصیص داده نشده' }, ...options];
}

function JournalLineFields({ line, index, editor, options, journal, opening }: {
  line: JournalEditor['lines'][number];
  index: number;
  editor: JournalEditor;
  options: Options;
  journal?: Journal;
  opening: boolean;
}) {
  const prefix = `lines.${line.key}`;
  const errors = editor.fieldErrors;
  const account = options.accounts.find(({ id }) => id === line.account_id);
  const change = (values: Partial<typeof line>) => editor.changeLine(line.key, values);
  const number = toPersianDigits(String(index + 1));
  const lineLabel = opening ? 'مانده' : 'ردیف';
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
    return (
      <SelectField id={`journal-${prefix}.${field}`} label={position ? `${label} · ${masterDataKind[position.type].label}` : label}
        required={position?.required} value={line[field] ?? ''} error={errors[`${prefix}.${field}`]}
        options={recordOptions(position ? options.records[position.type] ?? [] : [], line[field], editor.branch)}
        onChange={(event) => change({ [field]: event.target.value })} />
    );
  }

  return (
    <li className="rounded-control border border-border p-3 sm:p-4">
      <fieldset className="grid min-w-0 gap-3 sm:grid-cols-2">
        <legend className="px-2 text-sm font-medium">{lineLabel} {number}</legend>
        <SelectField id={`journal-${prefix}.account_id`} label="حساب معین" placeholder="انتخاب حساب معین" required
          value={line.account_id} options={accounts} error={errors[`${prefix}.account_id`]}
          onChange={(event) => {
            const selected = options.accounts.find(item => item.id === event.target.value);
            const balance = selected?.normal_balance;
            change({ account_id: event.target.value, detail1_id: null, detail2_id: null,
              ...(opening && (balance === 'debit' || balance === 'credit') ? { side: balance } : {}) });
          }} />
        <SelectField id={`journal-${prefix}.side`} label={opening ? "ماهیت مانده" : "طرف حسابداری"} value={line.side}
          options={[{ value: 'debit', label: 'بدهکار' }, { value: 'credit', label: 'بستانکار' }]}
          onChange={(event) => change({ side: event.target.value === 'credit' ? 'credit' : 'debit' })} />
        <AmountField id={`journal-${prefix}.amount`} label={`مبلغ (${line.unit === 'toman' ? 'تومان' : 'ریال'})`} required
          value={line.amount} error={errors[`${prefix}.amount`]} onValueChange={(amount) => change({ amount })} />
        <SelectField id={`journal-${prefix}.unit`} label="واحد مبلغ" value={line.unit}
          options={[{ value: 'rial', label: 'ریال' }, { value: 'toman', label: 'تومان' }]}
          onChange={(event) => change({ unit: event.target.value === 'toman' ? 'toman' : 'rial' })} />
        {detail('detail1_id', account?.detail1, 'تفصیلی اول')}
        {detail('detail2_id', account?.detail2, 'تفصیلی دوم')}
        {dimensions.map(({ kind, field }) => options.records[kind]?.length || line[field] ? (
          <SelectField key={kind} id={`journal-${prefix}.${field}`} label={masterDataKind[kind].label}
            value={line[field] ?? ''} options={recordOptions(options.records[kind] ?? [], line[field], editor.branch)}
            error={errors[`${prefix}.${field}`]} onChange={(event) => change({ [field]: event.target.value })} />
        ) : null)}
        <TextField id={`journal-${prefix}.description`} label={opening ? "شرح مانده" : "شرح ردیف"} maxLength={500} value={line.description ?? ''}
          onChange={(event) => change({ description: event.target.value })} error={errors[`${prefix}.description`]} />
        {editor.lines.length > 2 ? (
          <Button className="self-end justify-self-end" variant="destructive" icon={<TrashIcon size={17} aria-hidden />}
            aria-label={`حذف ${lineLabel} ${number}`} onClick={() => editor.removeLine(line.key)}>حذف {lineLabel}</Button>
        ) : null}
      </fieldset>
    </li>
  );
}

export function JournalTotals({ debit, credit, difference, unit }: { debit: string; credit: string; difference?: string; unit: DisplayUnit }) {
  return (
    <dl className="grid gap-3 rounded-control bg-canvas p-3 text-sm sm:grid-cols-3">
      <div>
        <dt className="text-muted">جمع بدهکار ({unitLabel[unit]})</dt>
        <dd className="mt-1 break-all font-medium tabular-nums">{formatJournalAmount(debit, unit)}</dd>
      </div>
      <div>
        <dt className="text-muted">جمع بستانکار ({unitLabel[unit]})</dt>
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
