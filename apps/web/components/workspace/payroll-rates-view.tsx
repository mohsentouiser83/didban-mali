"use client";

import { CalendarCheckIcon, PlusIcon, TrashIcon, UploadSimpleIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { EmptyState, ErrorState, LoadingState, StatusMessage } from "@/components/ui/content-states";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input, Textarea } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { SingleFilePicker } from "@/components/ui/single-file-picker";
import { DataTable, type DataTableColumn } from "@/components/ui/table";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import {
  PAYROLL_FACTOR_FIELDS,
  PAYROLL_MONEY_FIELDS,
  PAYROLL_RATE_FIELD_LABELS,
  trimDecimal,
  usePayrollRates,
  type PayrollRateSet,
  type PayrollTaxBracket,
} from "@/hooks/use-payroll-rates";
import { amount, displayDate, persian } from "@/lib/utils";
import { NoCompany, PageHeader, Panel } from "./page-parts";

const STATUS_LABELS: Record<string, string> = {
  draft: "پیش‌نویس",
  verified: "تأییدشده",
  superseded: "جایگزین‌شده",
};

function RateStatusBadge({ status }: { status: string }) {
  const tone = status === "verified" ? "success" : status === "draft" ? "warning" : "neutral";
  return <Badge tone={tone}>{STATUS_LABELS[status] || "نامشخص"}</Badge>;
}

function show(value: string | null | undefined) {
  const text = trimDecimal(value);
  return text ? amount(text) : "—";
}

export function PayrollRatesView() {
  const v = usePayrollRates();
  if (!v.workspace.company) return <NoCompany />;

  const loading = v.access.loading || (v.access.canView && v.resource.loading && !v.resource.data);
  const busy = v.command.busy;
  const selected = v.selected;

  const columns: DataTableColumn<PayrollRateSet>[] = [
    { key: "jalali_year", header: "سال", sortable: true, render: (row) => persian(row.jalali_year) },
    { key: "effective_from", header: "از تاریخ", render: (row) => displayDate(row.effective_from) },
    { key: "daily_min_wage", header: "حداقل مزد روزانه (ریال)", numeric: true, render: (row) => show(row.daily_min_wage) },
    { key: "insurance_ceiling", header: "سقف بیمه (ریال)", numeric: true, render: (row) => show(row.insurance_ceiling) },
    { key: "status", header: "وضعیت", render: (row) => <RateStatusBadge status={row.status} /> },
    { key: "source_reference", header: "مرجع", render: (row) => row.source_reference || "—" },
    {
      key: "actions",
      header: "عملیات",
      align: "end",
      render: (row) => (
        <TableRowActions label={`عملیات نرخ‌های سال ${persian(row.jalali_year)}`}>
          <TableRowAction kind="view" onClick={() => v.openView(row)}>مشاهده</TableRowAction>
          {v.canManage && row.status === "draft" && (
            <>
              <TableRowAction kind="edit" onClick={() => v.openEdit(row)}>ویرایش پیش‌نویس</TableRowAction>
              <TableRowAction kind="approve" onClick={() => v.openVerify(row)}>بررسی و تأیید</TableRowAction>
            </>
          )}
        </TableRowActions>
      ),
    },
  ];

  function setField(key: string, value: string) {
    v.setForm((form) => ({ ...form, [key]: value }));
  }

  function setBracket(index: number, patch: Partial<PayrollTaxBracket>) {
    v.setForm((form) => ({
      ...form,
      tax_brackets_monthly: form.tax_brackets_monthly.map((b, i) => (i === index ? { ...b, ...patch } : b)),
    }));
  }

  return (
    <>
      <PageHeader
        title="نرخ‌های قانونی حقوق"
        icon={CalendarCheckIcon}
        action={
          v.canManage ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" onClick={v.openImport}>
                <UploadSimpleIcon aria-hidden />
                ورود از فایل
              </Button>
              <Button onClick={v.openCreate}>
                <PlusIcon aria-hidden />
                نرخ‌های جدید
              </Button>
            </div>
          ) : undefined
        }
      />

      <div className="space-y-4">
        {v.reminder?.show_next_year_reminder && (
          <StatusMessage>
            {v.reminder.message ||
              `نرخ‌های تأییدشدهٔ سال ${persian(v.reminder.target_jalali_year)} هنوز ثبت نشده است. تا تأیید نرخ‌ها، محاسبهٔ حقوق آن سال با هشدار «نرخ تأییدنشده» انجام می‌شود.`}
          </StatusMessage>
        )}
        {v.disclaimer && <StatusMessage tone="primary">{v.disclaimer}</StatusMessage>}

        <Panel>
          {loading ? (
            <LoadingState variant="table" label="در حال دریافت نرخ‌ها" />
          ) : v.access.error ? (
            <ErrorState message={v.access.error.message} />
          ) : v.resource.error ? (
            <ErrorState message={v.resource.error.message} />
          ) : v.items.length === 0 ? (
            <EmptyState
              title="هنوز نرخی ثبت نشده"
              description="برای هر سال، نرخ‌های قانونی را به‌صورت پیش‌نویس ثبت و پس از تطبیق با بخشنامهٔ رسمی تأیید کنید."
            />
          ) : (
            <DataTable columns={columns} data={v.items} />
          )}
        </Panel>
      </div>

      <Drawer
        title={selected ? `ویرایش پیش‌نویس نرخ‌های ${persian(selected.jalali_year)}` : "نرخ‌های جدید"}
        open={v.drawer === "edit"}
        onOpenChange={(open) => !open && v.close()}
        className="sm:max-w-2xl"
      >
        <Form
          onSubmit={(event) => {
            event.preventDefault();
            v.save();
          }}
          fieldErrors={v.command.error?.fields}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id="pr-jalali_year" label="سال شمسی" required>
              <Input
                id="pr-jalali_year"
                name="jalali_year"
                required
                inputMode="numeric"
                dir="ltr"
                pattern="1[34][0-9]{2}"
                placeholder="1405"
                value={v.form.jalali_year}
                onChange={(e) => setField("jalali_year", e.target.value)}
              />
            </Field>
            <Field id="pr-effective_from" label="تاریخ شروع اعتبار" required>
              <PersianDatePicker
                id="pr-effective_from"
                name="effective_from"
                required
                value={v.form.effective_from}
                onChange={(value) => setField("effective_from", value)}
              />
            </Field>
            {PAYROLL_MONEY_FIELDS.map((key) => (
              <Field key={key} id={`pr-${key}`} label={PAYROLL_RATE_FIELD_LABELS[key]} required={key === "daily_min_wage"}>
                <AmountInput
                  id={`pr-${key}`}
                  name={key}
                  required={key === "daily_min_wage"}
                  value={v.form[key]}
                  onValueChange={(value) => setField(key, value)}
                />
              </Field>
            ))}
            {PAYROLL_FACTOR_FIELDS.map((key) => (
              <Field key={key} id={`pr-${key}`} label={PAYROLL_RATE_FIELD_LABELS[key]}>
                <Input
                  id={`pr-${key}`}
                  name={key}
                  inputMode="decimal"
                  dir="ltr"
                  value={v.form[key]}
                  onChange={(e) => setField(key, e.target.value)}
                />
              </Field>
            ))}
          </div>

          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-ink">پله‌های مالیات ماهانه</span>
              <Button
                type="button"
                variant="secondary"
                disabled={v.form.tax_brackets_monthly.length >= 20}
                onClick={() =>
                  v.setForm((form) => ({
                    ...form,
                    tax_brackets_monthly: [...form.tax_brackets_monthly, { lower: "", upper: "", rate: "" }],
                  }))
                }
              >
                <PlusIcon aria-hidden />
                افزودن پله
              </Button>
            </div>
            {v.form.tax_brackets_monthly.length === 0 && (
              <p className="text-sm text-muted">پله‌ای تعریف نشده است.</p>
            )}
            {v.form.tax_brackets_monthly.map((bracket, index) => (
              <div key={index} className="grid items-end gap-3 rounded-2xl border border-line bg-surface-subtle/50 p-3 sm:grid-cols-[1fr_1fr_8rem_auto]">
                <Field id={`pr-bracket-lower-${index}`} label="از مبلغ (ریال)" required>
                  <AmountInput id={`pr-bracket-lower-${index}`} required value={bracket.lower} onValueChange={(value) => setBracket(index, { lower: value })} />
                </Field>
                <Field id={`pr-bracket-upper-${index}`} label="تا مبلغ (ریال)" required>
                  <AmountInput id={`pr-bracket-upper-${index}`} required value={bracket.upper} onValueChange={(value) => setBracket(index, { upper: value })} />
                </Field>
                <Field id={`pr-bracket-rate-${index}`} label="نرخ" required>
                  <Input id={`pr-bracket-rate-${index}`} required inputMode="decimal" dir="ltr" placeholder="0.10" value={bracket.rate} onChange={(e) => setBracket(index, { rate: e.target.value })} />
                </Field>
                <Button
                  type="button"
                  variant="ghost"
                  aria-label={`حذف پلهٔ ${persian(index + 1)}`}
                  onClick={() =>
                    v.setForm((form) => ({
                      ...form,
                      tax_brackets_monthly: form.tax_brackets_monthly.filter((_, i) => i !== index),
                    }))
                  }
                >
                  <TrashIcon aria-hidden />
                </Button>
              </div>
            ))}
          </div>

          <Field id="pr-source_reference" label="مرجع (شمارهٔ بخشنامه یا مصوبه)">
            <Input id="pr-source_reference" name="source_reference" maxLength={300} value={v.form.source_reference} onChange={(e) => setField("source_reference", e.target.value)} />
          </Field>
          <Field id="pr-notes" label="یادداشت">
            <Textarea id="pr-notes" name="notes" maxLength={1000} value={v.form.notes} onChange={(e) => setField("notes", e.target.value)} />
          </Field>

          <StatusMessage tone="primary">
            این نرخ‌ها به‌صورت پیش‌نویس ذخیره می‌شوند و تا تأیید صریح، در محاسبهٔ حقوق به‌عنوان نرخ تأییدشده به کار نمی‌روند.
          </StatusMessage>
          <FormMessage error>{v.command.error?.message}</FormMessage>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" busy={busy}>ذخیرهٔ پیش‌نویس</Button>
            <Button type="button" variant="secondary" disabled={busy} onClick={v.close}>انصراف</Button>
          </div>
        </Form>
      </Drawer>

      <Drawer
        title={selected ? `نرخ‌های سال ${persian(selected.jalali_year)}` : "نرخ‌ها"}
        open={v.drawer === "view" && !!selected}
        onOpenChange={(open) => !open && v.close()}
        className="sm:max-w-2xl"
      >
        {selected && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <RateStatusBadge status={selected.status} />
              <span className="text-sm text-muted">از {displayDate(selected.effective_from)} · نسخهٔ {persian(selected.version)}</span>
            </div>
            <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
              {[...PAYROLL_MONEY_FIELDS, ...PAYROLL_FACTOR_FIELDS].map((key) => (
                <div key={key}>
                  <dt className="text-xs text-muted">{PAYROLL_RATE_FIELD_LABELS[key]}</dt>
                  <dd className="font-medium tabular-nums" dir="ltr">{show(selected[key])}</dd>
                </div>
              ))}
            </dl>
            <div>
              <h3 className="mb-2 text-sm font-medium">پله‌های مالیات ماهانه</h3>
              {selected.tax_brackets_monthly.length === 0 ? (
                <p className="text-sm text-muted">پله‌ای ثبت نشده است.</p>
              ) : (
                <ul className="space-y-1 text-sm">
                  {selected.tax_brackets_monthly.map((b, i) => (
                    <li key={i}>
                      از {show(b.lower)} تا {show(b.upper)} ریال: نرخ {show(b.rate)}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <p className="text-sm">مرجع: {selected.source_reference || "—"}</p>
            {selected.verified_at && <p className="text-sm">تاریخ تأیید: {displayDate(selected.verified_at)}</p>}
            {selected.notes && <p className="text-sm leading-7">{selected.notes}</p>}
          </div>
        )}
      </Drawer>

      <Drawer
        title={selected ? `تأیید نرخ‌های سال ${persian(selected.jalali_year)}` : "تأیید نرخ‌ها"}
        open={v.drawer === "verify" && !!selected}
        onOpenChange={(open) => !open && v.close()}
      >
        {selected && (
          <Form
            onSubmit={(event) => {
              event.preventDefault();
              v.verify();
            }}
            fieldErrors={v.command.error?.fields}
          >
            <StatusMessage>
              با تأیید، این نسخه (نسخهٔ {persian(selected.version)}) نرخ معتبر سال {persian(selected.jalali_year)} می‌شود و نسخهٔ تأییدشدهٔ قبلی همان سال جایگزین‌شده علامت می‌خورد. اجراهای قبلی حقوق با نرخ‌های ذخیره‌شدهٔ خودشان باقی می‌مانند.
            </StatusMessage>
            <Field id="pr-verify-source_reference" label="مرجع رسمی">
              <Input id="pr-verify-source_reference" name="source_reference" maxLength={300} value={v.verifySource} onChange={(e) => v.setVerifySource(e.target.value)} />
            </Field>
            <Checkbox
              id="pr-verify-confirm"
              checked={v.verifyConfirmed}
              onCheckedChange={v.setVerifyConfirmed}
              label="مقادیر این نسخه را با بخشنامهٔ رسمی تطبیق داده‌ام."
            />
            <FormMessage error>{v.command.error?.message}</FormMessage>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" busy={busy} disabled={!v.verifyConfirmed}>تأیید نرخ‌ها</Button>
              <Button type="button" variant="secondary" disabled={busy} onClick={v.close}>انصراف</Button>
            </div>
          </Form>
        )}
      </Drawer>

      <Drawer title="ورود نرخ‌ها از فایل" open={v.drawer === "import"} onOpenChange={(open) => !open && v.close()}>
        <div className="space-y-4">
          <p className="text-sm leading-7 text-muted">
            یک فایل JSON با نرخ‌های یک سال انتخاب کنید. نتیجه فقط یک پیش‌نویس است و پیش از استفاده باید بررسی و تأیید شود.
          </p>
          <SingleFilePicker accept="application/json,.json" busy={busy} disabled={busy} label="انتخاب فایل JSON" onFile={(file) => void v.importFile(file)} />
          <FormMessage error>{v.importError || v.command.error?.message}</FormMessage>
        </div>
      </Drawer>
    </>
  );
}
