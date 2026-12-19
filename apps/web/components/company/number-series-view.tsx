'use client';

import { CheckIcon, HashIcon, ListNumbersIcon, LockSimpleIcon, PencilSimpleIcon } from '@phosphor-icons/react';
import { useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { CompactSelect } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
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
  return `${prefix.trim().toUpperCase() || '—'}-${year}-${String(next).padStart(width, '0')}`;
}

export function NumberSeriesView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const settings = useResource(`company-settings:${companyId}`, (signal) => companyApi.settings(companyId, { signal }));
  const currentYear = settings.data?.current_fiscal_year.name ?? null;
  const [year, setYear] = useState<number | null>(null);
  const shownYear = year ?? currentYear;
  const series = useResource(shownYear ? `number-series:${companyId}:${shownYear}` : null, (signal) =>
    companyApi.numberSeries(companyId, shownYear, { signal }),
  );
  const [editing, setEditing] = useState<NumberSeries | null>(null);
  const canEdit = can('company_settings', 'edit');

  const yearOptions = currentYear
    ? [currentYear, currentYear + 1].map((value) => ({
        value: String(value),
        label: `سال مالی ${toPersianDigits(String(value))}${value === currentYear ? ' (جاری)' : ''}`,
      }))
    : [];

  const failed = settings.error ?? series.error;
  const loading = series.data === undefined && (settings.loading || series.loading || !shownYear);

  return (
    <>
      <PageHeader
        icon={<ListNumbersIcon size={24} weight="duotone" />}
        title="شمارهگذاری اسناد"
        description="پیشوند و تعداد رقم شمارهٔ هر نوع سند در هر سال مالی"
        actions={
          yearOptions.length ? (
            <CompactSelect
              id="series-year"
              label="سال مالی"
              value={String(shownYear)}
              onChange={(event) => setYear(Number(event.target.value))}
              options={yearOptions}
            />
          ) : null
        }
      />
      <Panel aria-label="سریهای شمارهٔ اسناد" className="flex flex-col gap-4">
        {shownYear && can('company_settings', 'export') ? (
          <div className="flex flex-wrap gap-2">
            <WorkbookExportLink companyId={companyId} kind="number-series" filters={{ fiscal_year: shownYear }} />
          </div>
        ) : null}
        {series.data === undefined && !loading && failed ? (
          <ErrorState
            message={errorMessage(failed)}
            action={
              <Button variant="secondary" onClick={settings.data ? series.reload : settings.reload}>
                تلاش دوباره
              </Button>
            }
          />
        ) : series.data === undefined ? (
          <SkeletonRows rows={2} />
        ) : (
          <>
            <Table stickyFirstColumn caption="سریهای شمارهٔ اسناد با نمونهٔ شمارهٔ بعدی و وضعیت">
              <THead>
                <tr>
                  <TH>نوع سند</TH>
                  <TH>شمارهٔ بعدی</TH>
                  <TH>آخرین شمارهٔ صادرشده</TH>
                  <TH>وضعیت</TH>
                  {canEdit ? (
                    <TH>
                      <span className="sr-only">عملیات</span>
                    </TH>
                  ) : null}
                </tr>
              </THead>
              <tbody>
                {series.data.map((row) => (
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
                      <TD className="text-end">
                        {row.locked ? null : (
                          <Button variant="secondary" icon={<PencilSimpleIcon size={16} aria-hidden />} onClick={() => setEditing(row)}>
                            ویرایش<span className="sr-only"> شمارهگذاری {row.label}</span>
                          </Button>
                        )}
                      </TD>
                    ) : null}
                  </TR>
                ))}
              </tbody>
            </Table>
            <p className="text-xs leading-6 text-muted">
              شمارهٔ هر سال مالی از ۱ شروع میشود و بیفاصله ادامه مییابد. پس از صدور نخستین شماره در یک سال، تنظیمات آن سال قفل
              میشود. سال تازه تنظیمات آخرین سال را به ارث میبرد.
            </p>
          </>
        )}
      </Panel>
      {editing ? (
        <EditSeriesDialog
          key={`${editing.document_type}:${editing.fiscal_year}:${editing.version}`}
          series={editing}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            series.setData((series.data ?? []).map((item) => (item.document_type === saved.document_type ? saved : item)));
            setEditing(null);
          }}
          onConflict={() => {
            setEditing(null);
            series.reload();
          }}
        />
      ) : null}
    </>
  );
}

function EditSeriesDialog({
  series,
  onClose,
  onSaved,
  onConflict,
}: {
  series: NumberSeries;
  onClose: () => void;
  onSaved: (series: NumberSeries) => void;
  onConflict: () => void;
}) {
  const { company } = useCompany();
  const toast = useToast();
  const [prefix, setPrefix] = useState(series.prefix);
  const [digits, setDigits] = useState(String(series.digits));
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('series');
  const digitCount = Number(digits);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors: Record<string, string> = {};
    if (!/^[A-Za-z][A-Za-z0-9]{0,9}$/.test(prefix.trim()))
      errors.prefix = 'پیشوند باید با حرف لاتین شروع شود و حداکثر ۱۰ حرف یا رقم لاتین داشته باشد.';
    if (!Number.isInteger(digitCount) || digitCount < MIN_DIGITS || digitCount > MAX_DIGITS)
      errors.digits = 'تعداد رقم باید بین ۳ تا ۱۰ باشد.';
    if (Object.keys(errors).length) return reject(errors);
    let conflicted = false;
    const saved = await submit(async () => {
      try {
        return await companyApi.updateSeries(company.company_id, series.document_type, series.fiscal_year, {
          version: series.version,
          prefix: prefix.trim(),
          digits: digitCount,
        });
      } catch (error) {
        if (isApiError(error) && error.status === 409 && !error.field) conflicted = true;
        throw error;
      }
    });
    if (saved) {
      toast.success(`شمارهگذاری «${saved.label}» ذخیره شد.`);
      onSaved(saved);
    } else if (conflicted) {
      toast.error('شمارهگذاری در این فاصله تغییر کرده است. فهرست تازه بارگذاری شد؛ دوباره بررسی کنید.');
      onConflict();
    }
  }

  return (
    <Dialog
      open
      onClose={busy ? () => undefined : onClose}
      title={`شمارهگذاری ${series.label}`}
      description={`سال مالی ${toPersianDigits(String(series.fiscal_year))}`}
      icon={<HashIcon size={22} weight="duotone" />}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <TextField
          id="series-prefix"
          label="پیشوند"
          icon={<HashIcon size={18} />}
          required
          ltr
          maxLength={10}
          data-initial-focus
          hint="حرف و رقم لاتین؛ با حرف شروع شود."
          value={prefix}
          onChange={(event) => setPrefix(event.target.value)}
          error={fieldErrors.prefix}
        />
        <TextField
          id="series-digits"
          label="تعداد رقم شماره"
          icon={<ListNumbersIcon size={18} />}
          required
          ltr
          type="number"
          inputMode="numeric"
          min={MIN_DIGITS}
          max={MAX_DIGITS}
          value={digits}
          onChange={(event) => setDigits(event.target.value)}
          error={fieldErrors.digits}
        />
        <div className="rounded-control bg-canvas px-4 py-3 text-sm" aria-live="polite">
          <span className="text-muted">نمونهٔ شمارهٔ بعدی: </span>
          <span dir="ltr" className="font-mono font-medium">
            {preview(prefix, series.fiscal_year, digitCount || series.digits, series.last_number + 1)}
          </span>
        </div>
        <FormMessage>{formError}</FormMessage>
        <div className="flex justify-end gap-3">
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" busy={busy} busyLabel="در حال ذخیره" icon={<CheckIcon size={18} aria-hidden />}>
            ذخیره
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
