'use client';
import { ChoiceField } from '@/components/ui/choice-field';

import { TableExchange, TableToolbarScope } from './table-tools';
import { Columns2Icon as ColumnsIcon } from '@solar-icons/react/line-duotone/columns-2';
import { FileDownloadIcon as FileArrowDownIcon } from '@solar-icons/react/line-duotone/file-download';
import { FileSendIcon as FileArrowUpIcon } from '@solar-icons/react/line-duotone/file-send';
import { FileSpreadsheetIcon as FileXlsIcon } from '@solar-icons/react/line-duotone/file-spreadsheet';
import { ListOrderedIcon as ListNumbersIcon } from '@solar-icons/react/linear/list-ordered';
import { TableIcon } from '@solar-icons/react/line-duotone/table';
import { useState, type FormEvent, type ReactNode } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FileField, FormMessage } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { SkeletonRows } from '@/components/ui/states';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useWorkbookImport } from '@/hooks/use-workbook-import';
import { errorMessage } from '@/lib/api/messages';
import { workbooksApi, type WorkbookImport, type WorkbookKind, type WorkbookMapping, type WorkbookMode } from '@/lib/api/workbooks';
import { toPersianDigits } from '@/lib/format';

type Props = {
  companyId: string;
  kind: WorkbookKind;
  title: string;
  onClose: () => void;
  onConfirmed: (item: WorkbookImport) => void;
  canExportPreview: boolean;
  renderResult?: (item: WorkbookImport) => ReactNode;
};

const rowErrors: Record<string, string> = {
  duplicate: 'ردیف تکراری',
  required: 'مقدار الزامی است',
  invalid_value: 'مقدار نامعتبر است',
  unbalanced_opening: 'جمع مانده‌های بدهکار و بستانکار برابر نیست.',
  text_required: 'سلول باید متنی باشد',
  unsupported_cell: 'فرمول یا خطای اکسل',
  too_long: 'مقدار طولانی است',
  conflict: 'با داده‌های فعلی سازگار نیست',
  forbidden: 'دسترسی ندارید',
  fiscal_period_closed: 'سال مالی بسته است',
};

const valueLabels: Record<string, Record<string, string>> = {
  calendar: { jalali: 'شمسی', solar: 'شمسی', gregorian: 'میلادی', miladi: 'میلادی' },
  side: { debit: 'بدهکار', credit: 'بستانکار' },
  unit: { rial: 'ریال', toman: 'تومان' },
};

export function WorkbookImportDrawer({ companyId, kind, title, onClose, onConfirmed, renderResult, canExportPreview }: Props) {
  const { item, error, denied, setSubmitted } = useWorkbookImport(companyId, kind);
  const [file, setFile] = useState<File>();
  const [mode, setMode] = useState<WorkbookMode>('standard');
  const [showMapping, setShowMapping] = useState(false);
  const { busy, fieldErrors, formError, reject, clearErrors, submit } = useFormSubmit('workbook-import');

  function show(next: WorkbookImport) {
    setSubmitted(next);
    setShowMapping(false);
    if (next.status === 'confirmed') onConfirmed(next);
  }

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return reject({ file: 'فایل اکسل را انتخاب کنید.' });
    const next = await submit(() => workbooksApi.upload(companyId, kind, mode, file));
    if (next) show(next);
  }

  async function review(mapping: WorkbookMapping) {
    if (!item) return;
    const next = await submit(() => workbooksApi.map(companyId, kind, item.id, item.version, mapping));
    if (next) show(next);
  }

  async function confirm() {
    if (item?.status !== 'ready' || item.rows.some((row) => row.errors.length)) return;
    const next = await submit(() => workbooksApi.confirm(companyId, kind, item.id, item.version));
    if (next) show(next);
  }

  function chooseAnother() {
    setSubmitted(undefined);
    setFile(undefined);
    setShowMapping(false);
    clearErrors();
  }

  return (
    <Dialog
      open
      placement="end"
      size="lg"
      title={title}
      icon={<FileXlsIcon size={22} />}
      onClose={busy ? () => undefined : onClose}
      footer={item?.status === 'ready' && !showMapping && !denied ? (
        <Button busy={busy} busyLabel="در حال تأیید" disabled={!item.rows.length || item.rows.some((row) => row.errors.length)} onClick={confirm}>
          تأیید ورود اطلاعات
        </Button>
      ) : undefined}
    >
      <div className="flex flex-col gap-4">
        {!item ? (
          <form noValidate onSubmit={upload} className="flex flex-col items-start gap-4 motion-surface">
            <ButtonLink
              href={workbooksApi.template(companyId, kind)}
              download
              prefetch={false}
              icon={<FileArrowDownIcon size={18} aria-hidden />}
            >
              دریافت قالب اکسل
            </ButtonLink>
            <div className="flex w-full flex-col gap-4 motion-surface">
              <ChoiceField label="نوع فایل" value={mode} options={[{value:"standard",label:"قالب استاندارد"},{value:"external",label:"فایل با ساختار دیگر"}]} onChange={value=>setMode(value)}/>
              <FileField id="workbook-import-file" label="فایل اکسل" required icon={<FileXlsIcon size={18} />}
                accept=".xlsx" data-initial-focus onChange={(event) => setFile(event.target.files?.[0])}
                hint={kind === 'opening-balances' ? 'مبالغ اعشاری را در سلول متنی وارد کنید.' : undefined}
                error={fieldErrors.file} />
            </div>
            <Button type="submit" busy={busy} busyLabel="در حال بارگذاری" icon={<FileArrowUpIcon size={18} aria-hidden />}>
              بارگذاری و پیش‌نمایش
            </Button>
          </form>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <bdi className="wrap-anywhere text-sm font-medium">{item.filename}</bdi>
              <Button variant="secondary" disabled={busy} onClick={chooseAnother}>انتخاب فایل دیگر</Button>
            </div>
            {denied ? null : item.status === 'processing' ? (
              <SkeletonRows rows={3} label="در حال آماده‌سازی پیش‌نمایش فایل" />
            ) : item.status === 'confirmed' ? (
              <div role="status" className="flex flex-col items-start gap-3 motion-surface">
                <Badge tone="success">ورود اطلاعات تأیید شد</Badge>
                {renderResult?.(item)}
                <ButtonLink href={workbooksApi.source(companyId, kind, item.id)} download prefetch={false}>دریافت فایل منبع</ButtonLink>
              </div>
            ) : item.status === 'needs_mapping' || showMapping ? (
              <MappingForm key={item.version} item={item} busy={busy} onReview={review} />
            ) : item.status === 'failed' ? (
              <FormMessage>{item.error === 'access_revoked' ? 'مجوز ورود اطلاعات لغو شده است.' : 'آماده‌سازی فایل انجام نشد.'}</FormMessage>
            ) : (
              <TableToolbarScope>
                {canExportPreview ? <TableExchange>
                  <TableDownloadLinks path={workbooksApi.preview(companyId, kind, item.id)} query={new URLSearchParams({ version: String(item.version) })} />
                </TableExchange> : null}
                <WorkbookPreview item={item} onEditMapping={mode === 'external' ? () => setShowMapping(true) : undefined} />
              </TableToolbarScope>
            )}
          </>
        )}
        <FormMessage>{formError ?? (error ? errorMessage(error) : null)}</FormMessage>
      </div>
    </Dialog>
  );
}

function MappingForm({ item, busy, onReview }: {
  item: WorkbookImport;
  busy: boolean;
  onReview: (mapping: WorkbookMapping) => void;
}) {
  const [sheet, setSheet] = useState(item.mapping?.sheet ?? item.sheets[0]?.name ?? '');
  const [headerRow, setHeaderRow] = useState(item.mapping?.header_row ?? 1);
  const [columns, setColumns] = useState(item.mapping?.columns ?? {});
  const choices = item.sheets.find((candidate) => candidate.name === sheet)?.header_rows ?? [];
  const headers = choices[headerRow - 1] ?? [];
  const selected = Object.values(columns).filter(Boolean);
  const valid = item.fields.every((field) => !field.required || columns[field.key])
    && new Set(selected).size === selected.length;

  return (
    <form className="flex flex-col gap-3" onSubmit={(event) => {
      event.preventDefault();
      if (valid) onReview({
        sheet, header_row: headerRow,
        columns: Object.fromEntries(Object.entries(columns).filter(([, column]) => column > 0)),
      });
    }}>
      <FormMessage tone="warning">
        {item.mapping_warning ? 'تطبیق هوشمند در دسترس نبود. ستون‌ها را بررسی کنید.' : null}
      </FormMessage>
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField id="workbook-sheet" label="برگه" icon={<TableIcon size={18} />} value={sheet}
          options={item.sheets.map((candidate) => ({ value: candidate.name, label: candidate.name }))}
          onChange={(event) => {
            setSheet(event.target.value);
            setHeaderRow(1);
            setColumns({});
          }} />
        <SelectField id="workbook-header" label="ردیف عنوان ستون‌ها" icon={<ListNumbersIcon size={18} />}
          value={String(headerRow)}
          options={choices.map((_, index) => ({ value: String(index + 1), label: toPersianDigits(String(index + 1)) }))}
          onChange={(event) => {
            setHeaderRow(Number(event.target.value));
            setColumns({});
          }} />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {item.fields.map((field) => (
          <SelectField key={field.key} id={`workbook-column-${field.key}`} label={field.label}
            icon={<ColumnsIcon size={18} />} required={field.required} value={String(columns[field.key] || '')}
            options={[{ value: '', label: 'بدون تطبیق' }, ...headers.map((header, index) => ({
              value: String(index + 1), label: `${toPersianDigits(String(index + 1))} · ${header || 'بدون عنوان'}`,
            }))]}
            onChange={(event) => setColumns((current) => ({ ...current, [field.key]: Number(event.target.value) }))} />
        ))}
      </div>
      <Button type="submit" className="self-end" disabled={!valid} busy={busy} busyLabel="در حال بررسی">پیش‌نمایش</Button>
    </form>
  );
}

function WorkbookPreview({ item, onEditMapping }: { item: WorkbookImport; onEditMapping?: () => void }) {
  const fields = item.fields.filter((field) =>
    field.required || item.rows.some((row) => row.values[field.key] != null || row.errors.some((issue) => issue.field === field.key)));
  const errorCount = item.rows.filter((row) => row.errors.length).length;
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Badge tone={errorCount ? 'warning' : 'success'}>
          {errorCount
            ? `${toPersianDigits(String(errorCount))} ردیف نیازمند بررسی`
            : `${toPersianDigits(String(item.rows.length))} ردیف آمادهٔ تأیید`}
        </Badge>
        {onEditMapping ? <Button variant="secondary" onClick={onEditMapping}>اصلاح تطبیق ستون‌ها</Button> : null}
      </div>
      <Table stickyFirstColumn searchScope="all" caption="پیش‌نمایش ردیف‌های فایل اکسل">
        <THead><tr><TH>ردیف</TH><TH>وضعیت</TH>{fields.map((field) => <TH key={field.key}>{field.label}</TH>)}</tr></THead>
        <tbody>
          {item.rows.map((row) => (
            <TR key={row.row}>
              <TD>{toPersianDigits(String(row.row))}</TD>
              <TD className="min-w-32">
                {row.errors.length ? (
                  <ul className="space-y-1 text-xs text-danger">
                    {row.errors.map((issue, index) => (
                      <li key={index}>
                        {item.fields.find((field) => field.key === issue.field)?.label ?? ''}
                        {issue.field ? ' · ' : ''}{rowErrors[issue.code] ?? 'ردیف را بررسی کنید'}
                      </li>
                    ))}
                  </ul>
                ) : <Badge tone="success">آماده</Badge>}
              </TD>
              {fields.map((field) => {
                const value = row.values[field.key];
                const identifier = field.key.endsWith('code') || field.key.endsWith('_id');
                const displayed = value && (valueLabels[field.key]?.[value] ?? (identifier ? value : toPersianDigits(value)));
                return (
                  <TD key={field.key} className="min-w-24">
                    <bdi dir={identifier ? 'ltr' : undefined}>{displayed ?? '—'}</bdi>
                  </TD>
                );
              })}
            </TR>
          ))}
        </tbody>
      </Table>
    </>
  );
}
