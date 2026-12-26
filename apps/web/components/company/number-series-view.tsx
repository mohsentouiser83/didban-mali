'use client';

import { CheckIcon } from '@solar-icons/react/linear/check';
import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';
import { ListOrderedIcon as ListNumbersIcon } from '@solar-icons/react/linear/list-ordered';
import { LockIcon as LockSimpleIcon } from '@solar-icons/react/line-duotone/lock';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { isApiError } from '@/lib/api/client';
import { companyApi, type NumberSeries } from '@/lib/api/company';
import { errorMessage } from '@/lib/api/messages';
import { toPersianDigits } from '@/lib/format';

const MIN_DIGITS = 3;
const MAX_DIGITS = 10;

function preview(prefix: string, year: number, digits: number, next: number): string {
  const width = Math.min(Math.max(digits, MIN_DIGITS), MAX_DIGITS);
  return `${prefix.trim() ? `${prefix.trim().toUpperCase()}-${year}-` : ''}${String(next).padStart(width, '0')}`;
}

export function NumberSeriesView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const { year } = useCompanyPeriod();
  const series = useResource(`number-series:${companyId}:${year ?? 'current'}`, (signal) =>
    companyApi.numberSeries(companyId, year ?? null, { signal }),
  );
  const shownYear = year ?? series.data?.[0]?.fiscal_year;
  const [editing, setEditing] = useState<NumberSeries | null>(null);
  const [adding, setAdding] = useState(false);
  const canEdit = can('document_numbering', 'edit');
  const available = (series.data ?? []).filter(row => !row.configured);
  const configured = (series.data ?? []).filter(row => row.configured);
  const failed = series.error;
  const loading = series.data === undefined && series.loading;

  return (
    <>
      <PageHeader
        icon={<ListNumbersIcon size={24} />}
        title="شماره‌گذاری اسناد"
        description="پیشوند و تعداد رقم شمارهٔ هر نوع سند در هر سال مالی"
        actions={canEdit && available.length > 0 ? (
          <Button icon={<PlusIcon size={18} />} onClick={() => setAdding(true)}>افزودن شماره‌گذاری</Button>
        ) : null}
      />
      <TableToolbarScope><Panel aria-label="سری‌های شمارهٔ اسناد" className="flex flex-col gap-4">
        {shownYear && can('document_numbering', 'export') ? (
          <TableExchange>
            <WorkbookExportLink companyId={companyId} kind="number-series" filters={{ fiscal_year: shownYear }} />
          </TableExchange>
        ) : null}
        {series.data === undefined && !loading && failed ? (
          <ErrorState
            message={errorMessage(failed)}
            action={
              <Button variant="secondary" onClick={series.reload}>
                تلاش دوباره
              </Button>
            }
          />
        ) : series.data === undefined ? (
          <SkeletonRows rows={2} />
        ) : (
          <>
            <Table stickyFirstColumn searchScope="all" caption="سری‌های شمارهٔ اسناد با نمونهٔ شمارهٔ بعدی و وضعیت">
              <THead>
                <tr>
                  <TH>نوع سند</TH>
                  <TH>شمارهٔ بعدی</TH>
                  <TH>آخرین شمارهٔ صادر‌شده</TH>
                  <TH>وضعیت</TH>
                  {canEdit ? (
                    <TH className="w-px">
                      <span className="sr-only">عملیات</span>
                    </TH>
                  ) : null}
                </tr>
              </THead>
              <tbody>
                {configured.map((row) => (
                  <TR key={row.document_type}>
                    <TD className="font-medium">{row.label}</TD>
                    <TD>
                      <span dir="ltr" className="whitespace-nowrap font-mono tabular-nums">
                        {row.example}
                      </span>
                    </TD>
                    <TD className="tabular-nums">{row.last_number ? toPersianDigits(String(row.last_number)) : 'هنوز صادر نشده'}</TD>
                    <TD>
                      {row.locked ? (
                        <Badge icon={<LockSimpleIcon size={14} aria-hidden />}>قفل</Badge>
                      ) : (
                        <Badge tone="success">قابل تغییر</Badge>
                      )}
                    </TD>
                    {canEdit ? (
                      <TD className="text-end w-px whitespace-nowrap">
                        {row.locked ? null : (
                          <RowActions label={`عملیات ${row.label}`} actions={[{
                        id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
                        onSelect: () => setEditing(row),
                      }]} />
                        )}
                      </TD>
                    ) : null}
                  </TR>
                ))}
              </tbody>
            </Table>
            <p className="text-xs leading-6 text-muted">
              برای انواع اسناد تعریف‌نشده، شماره‌گذاری پیش‌فرض هنگام صدور نخستین شماره ایجاد می‌شود. شمارهٔ هر سال مالی از ۱ شروع می‌شود و بی‌فاصله ادامه می‌یابد. پس از صدور نخستین شماره در یک سال، تنظیمات آن سال قفل
              می‌شود. سال تازه تنظیمات آخرین سال را به ارث می‌برد.
            </p>
          </>
        )}
      </Panel></TableToolbarScope>
      <DialogPresence>{adding || editing ? (
        <EditSeriesDialog
          key={editing ? `${editing.document_type}:${editing.fiscal_year}:${editing.version}` : `add:${shownYear}`}
          initialSeries={editing}
          available={available}
          onClose={() => { setEditing(null); setAdding(false); }}
          onSaved={(saved) => {
            series.setData((series.data ?? []).map((item) => (item.document_type === saved.document_type ? saved : item)));
            setEditing(null);
            setAdding(false);
            series.reload();
          }}
          onConflict={() => {
            setEditing(null);
            setAdding(false);
            series.reload();
          }}
        />
      ) : null}</DialogPresence>
    </>
  );
}

function EditSeriesDialog({
  initialSeries,
  available,
  onClose,
  onSaved,
  onConflict,
}: {
  initialSeries: NumberSeries | null;
  available: NumberSeries[];
  onClose: () => void;
  onSaved: (series: NumberSeries) => void;
  onConflict: () => void;
}) {
  const { company } = useCompany();
  const toast = useToast();
  const [selected, setSelected] = useState(initialSeries?.document_type ?? '');
  const series = initialSeries ?? available.find(row => row.document_type === selected);
  const [prefix, setPrefix] = useState(initialSeries?.prefix ?? '');
  const [digits, setDigits] = useState(String(initialSeries?.digits ?? 6));
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('series');
  const digitCount = Number(digits);
  const prefixed = series?.document_type === 'journal' || series?.document_type === 'sales_invoice';

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!series) return reject({ document_type: 'نوع سند را انتخاب کنید.' });
    const errors: Record<string, string> = {};
    if (prefixed && !/^[A-Za-z][A-Za-z0-9]{0,9}$/.test(prefix.trim()))
      errors.prefix = 'پیشوند باید با حرف لاتین شروع شود و حداکثر ۱۰ حرف یا رقم لاتین داشته باشد.';
    if (!Number.isInteger(digitCount) || digitCount < MIN_DIGITS || digitCount > MAX_DIGITS)
      errors.digits = 'تعداد رقم باید بین ۳ تا ۱۰ باشد.';
    if (Object.keys(errors).length) return reject(errors);
    let conflicted = false;
    const saved = await submit(async () => {
      try {
        return await companyApi.updateSeries(company.company_id, series.document_type, series.fiscal_year, {
          version: series.version,
          prefix: prefixed ? prefix.trim() : '',
          digits: digitCount,
        });
      } catch (error) {
        if (isApiError(error) && error.status === 409 && !error.field) conflicted = true;
        throw error;
      }
    });
    if (saved) {
      toast.success(`شماره‌گذاری «${saved.label}» ذخیره شد.`);
      onSaved(saved);
    } else if (conflicted) {
      toast.error('شماره‌گذاری در این فاصله تغییر کرده است. فهرست تازه بارگذاری شد؛ دوباره بررسی کنید.');
      onConflict();
    }
  }

  return (
    <Dialog
      open
      onClose={busy ? () => undefined : onClose}
      title={initialSeries ? `شماره‌گذاری ${initialSeries.label}` : "افزودن شماره‌گذاری"}
      description={series ? `سال مالی ${toPersianDigits(String(series.fiscal_year))}` : undefined}
      icon={<HashIcon size={22} />}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        {!initialSeries && <SelectField id="series-document_type" label="نوع سند" required
          placeholder="انتخاب نوع سند" value={selected} disabled={busy}
          options={available.map(row => ({ value: row.document_type, label: row.label }))}
          error={fieldErrors.document_type} onChange={event => {
            const row = available.find(item => item.document_type === event.target.value);
            setSelected(event.target.value);
            setPrefix(row?.prefix ?? '');
            setDigits(String(row?.digits ?? 6));
          }} />}
        {prefixed && <TextField
          id="series-prefix"
          label="پیشوند"
          icon={<HashIcon size={18} />}
          required
          ltr
          maxLength={10}
          disabled={!series || busy}
          data-initial-focus={initialSeries ? true : undefined}
          hint="حرف و رقم لاتین؛ با حرف شروع شود."
          value={prefix}
          onChange={(event) => setPrefix(event.target.value)}
          error={fieldErrors.prefix}
        />}
        <TextField
          id="series-digits"
          data-initial-focus={initialSeries && !prefixed ? true : undefined}
          label="تعداد رقم شماره"
          icon={<ListNumbersIcon size={18} />}
          required
          ltr
          type="number"
          inputMode="numeric"
          disabled={!series || busy}
          min={MIN_DIGITS}
          max={MAX_DIGITS}
          value={digits}
          onChange={(event) => setDigits(event.target.value)}
          error={fieldErrors.digits}
        />
        {series && <div className="rounded-control border border-border bg-surface px-4 py-3 text-sm" aria-live="polite">
          <span className="text-muted">نمونهٔ شمارهٔ بعدی: </span>
          <span dir="ltr" className="font-mono font-medium">
            {preview(prefix, series.fiscal_year, digitCount || series.digits, series.last_number + 1)}
          </span>
        </div>}
        <FormMessage>{formError}</FormMessage>
        <div className="flex justify-end gap-3">
          <Button variant="cancel" onClick={onClose} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" disabled={!series} busy={busy} busyLabel="در حال ذخیره" icon={<CheckIcon size={18} aria-hidden />}>
            ذخیره
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
