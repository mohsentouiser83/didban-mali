"use client";

import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import {
  UsersThreeIcon,
  PlusIcon,
  BooksIcon,
  PencilSimpleIcon,
  EyeIcon,
  CheckCircleIcon,
  ClockIcon,
  WalletIcon,
  ReceiptIcon,
  ShieldCheckIcon,
  DownloadSimpleIcon,
  CalculatorIcon,
  CalendarCheckIcon,
} from "@phosphor-icons/react";
import { usePayrollDashboard } from "@/hooks/use-payroll-dashboard";
import { SlipArrearsDrawer } from "./slip-arrears-drawer";
import { Button, buttonClass } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import {
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableRowHeader,
  TableCell,
  TableEmptyCell,
  resolveImportedColumnIndex,
  type ParsedTableImport,
} from "@/components/ui/table";
import { api, type PayrollShiftType } from "@/lib/api";
import { tehranToday } from "@/lib/date-utils";
import { parseImportDate, parseImportNumber, runBatchImport } from "@/lib/excel-import-helpers";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Input, AmountInput } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { NoCompany, PageHeader, Panel, PeriodFilter } from "./page-parts";
import { amount, displayDate, persian } from "@/lib/utils";

const monthNames = [
  "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
  "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
];

function downloadFile(filename: string, content: string) {
  const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

const SHIFT_TYPE_OPTIONS: { value: PayrollShiftType; label: string }[] = [
  { value: "none", label: "بدون نوبتکاری" },
  { value: "morning_evening", label: "صبح و عصر (۱۰٪)" },
  { value: "morning_evening_night", label: "صبح، عصر و شب (۱۵٪)" },
  { value: "morning_night", label: "صبح و شب (۲۲.۵٪)" },
  { value: "evening_night", label: "عصر و شب (۲۲.۵٪)" },
];

export function PayrollDashboardView() {
  const v = usePayrollDashboard();
  if (!v.workspace.company) return <NoCompany />;

  const currentRun = v.selectedRun;

  return (
    <>
      <PageHeader
        title="لیست حقوق و فیش‌ها"
        icon={UsersThreeIcon}
        action={
          <div className="flex flex-wrap gap-2">
            {v.canPrepare && (
              <Button variant="primary" onClick={v.openCreateRun} disabled={!v.workspace.periodId}>
                <PlusIcon size={18} aria-hidden />
                ایجاد لیست حقوق جدید
              </Button>
            )}
            <Button variant="secondary" onClick={v.openReverseCalculator}>
              <CalculatorIcon size={18} aria-hidden />
              محاسبه معکوس حقوق
            </Button>
            {currentRun && (
              <>
                {v.canPrepare && currentRun.status === "calculated" && (
                  <Button variant="secondary" onClick={v.openAttendance}>
                    <CalendarCheckIcon size={18} aria-hidden />
                    کارکرد ماهانه پرسنل
                  </Button>
                )}
                <Button variant="secondary" onClick={() => v.setInsuranceDiskOpen(true)}>
                  <ShieldCheckIcon size={18} aria-hidden />
                  لیست بیمه تامین اجتماعی
                </Button>
                <Button variant="secondary" onClick={() => v.setTaxDiskOpen(true)}>
                  <ReceiptIcon size={18} aria-hidden />
                  لیست مالیات حقوق
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => v.downloadRunFile("bank-transfer.xlsx")}
                  disabled={!v.selectedRunId}
                >
                  <DownloadSimpleIcon size={18} aria-hidden />
                  فایل انتقال بانکی
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => v.downloadRunFile("payslips.pdf")}
                  disabled={!v.selectedRunId}
                >
                  <DownloadSimpleIcon size={18} aria-hidden />
                  فیشهای حقوقی PDF
                </Button>
              </>
            )}
            {v.canPrepare && currentRun?.status === "calculated" && (
              <Button variant="secondary" onClick={v.openDraft} busy={v.command.busy}>
                <BooksIcon size={18} aria-hidden />
                صدور پیش‌نویس سند حسابداری
              </Button>
            )}
            {v.canPrepare && (currentRun?.status === "approved" || currentRun?.status === "posted") && (
              <Button variant="secondary" onClick={v.openAccrualDraft} busy={v.command.busy}>
                <BooksIcon size={18} aria-hidden />
                پیشنویس ذخیره عیدی و سنوات
              </Button>
            )}
            {v.canPrepare && currentRun?.status === "posted" && (
              <Button variant="secondary" onClick={v.openPaymentDraft} busy={v.command.busy}>
                <WalletIcon size={18} aria-hidden />
                ایجاد پیش‌نویس پرداخت حقوق
              </Button>
            )}
          </div>
        }
      />

      <PeriodFilter />

      {v.loading ? (
        <LoadingState label="در حال بارگذاری لیست‌های حقوق..." />
      ) : v.error ? (
        <ErrorState message={v.error.message} />
      ) : (
        <div className="space-y-6">
          <Panel title="فهرست لیست‌های حقوق ماهانه">
            <Table
              title="فهرست لیست‌های حقوق ماهانه"
              importTarget="payroll_runs"
              onImport={v.canPrepare && v.workspace.periodId ? async (parsed: ParsedTableImport) => {
                if (!v.workspace.company || !v.workspace.periodId || !parsed.rows.length) return;
                const titleIdx = resolveImportedColumnIndex(parsed, "title", ["عنوان", "عنوان لیست", "title"]);
                const yearIdx = resolveImportedColumnIndex(parsed, "year", ["سال", "year"]);
                const monthIdx = resolveImportedColumnIndex(parsed, "month", ["ماه", "month"]);
                const dateIdx = resolveImportedColumnIndex(parsed, "calculation_date", ["تاریخ", "تاریخ محاسبه", "calculation_date"]);
                const fallbackDate = tehranToday();
                const payloads: Record<string, unknown>[] = [];
                for (const row of parsed.rows) {
                  const rowTitle = titleIdx >= 0 ? String(row[titleIdx] ?? "").trim() : "";
                  const yearVal = yearIdx >= 0 ? parseImportNumber(row[yearIdx]) : NaN;
                  const monthVal = monthIdx >= 0 ? parseImportNumber(row[monthIdx]) : NaN;
                  if (!rowTitle || !Number.isFinite(yearVal) || !Number.isFinite(monthVal)) continue;
                  payloads.push({
                    period_id: v.workspace.periodId,
                    title: rowTitle,
                    year: Math.round(yearVal),
                    month: Math.min(12, Math.max(1, Math.round(monthVal))),
                    calculation_date: (dateIdx >= 0 ? parseImportDate(row[dateIdx]) : null) ?? fallbackDate,
                  });
                }
                await runBatchImport(
                  payloads,
                  (body) => api(`/companies/${v.workspace.company!.id}/payroll/runs`, { method: "POST", body }),
                  "لیست حقوق",
                  () => v.refresh(),
                );
              } : undefined}
            >
              <TableHeader>
                <TableRow>
                  <TableHead>عنوان لیست</TableHead>
                  <TableHead>ماه و سال</TableHead>
                  <TableHead>تعداد افراد</TableHead>
                  <TableHead>وضعیت نرخ</TableHead>
                  <TableHead>وضعیت محاسبه و ثبت</TableHead>
                  <TableHead className="text-end">عملیات</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {v.runs.length === 0 ? (
                  <TableEmptyCell colSpan={6} title="هیچ لیست حقوقی ایجاد نشده است" />
                ) : v.runs.map((run) => {
                  const isSelected = run.id === v.selectedRunId;
                  return (
                    <TableRow key={run.id} className={isSelected ? "bg-primary-soft/30" : undefined}>
                      <TableRowHeader className="font-medium">{run.title}</TableRowHeader>
                      <TableCell>{monthNames[run.month - 1]} {persian(run.year)}</TableCell>
                      <TableCell className="tabular-nums">
                        {run.slips_count != null ? `${persian(run.slips_count)} نفر` : "—"}
                      </TableCell>
                      <TableCell>
                        {run.rate_status === "unverified_period_rates" ? (
                          <span className="inline-flex rounded bg-warning-soft px-2 py-0.5 text-xs text-warning">
                            جدول {persian(run.rate_table_year ?? 1403)} (نیاز به بررسی نرخ)
                          </span>
                        ) : (
                          <span className="text-xs text-muted">نرخ {persian(run.year)}</span>
                        )}
                      </TableCell>
                      <TableCell>
                        {run.status === "posted" ? (
                          <span className="inline-flex items-center gap-1 rounded bg-success-soft px-2 py-0.5 text-xs text-success">
                            سند ثبت‌شده
                          </span>
                        ) : run.status === "approved" ? (
                          <span className="inline-flex items-center gap-1 rounded bg-primary-soft px-2 py-0.5 text-xs text-primary">
                            پیش‌نویس سند صادرشده
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded bg-warning-soft px-2 py-0.5 text-xs text-warning">
                            محاسبه‌شده (پیش‌نویس)
                          </span>
                        )}
                      </TableCell>
                      <TableCell className="text-end">
                        <Button
                          variant={isSelected ? "primary" : "secondary"}
                          className="min-h-8 px-3 text-xs"
                          onClick={() => v.setSelectedRunId(run.id)}
                        >
                          {isSelected ? "فیش‌های فعال" : "مشاهده فیش‌ها"}
                        </Button>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </Panel>

          {/* نوار انتخاب دوره و لیست حقوق */}
          <Panel>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <span className="text-sm font-medium text-foreground">انتخاب لیست حقوق ماه:</span>
                <div className="w-64">
                  <Select
                    aria-label="انتخاب لیست حقوق ماه"
                    placeholder="انتخاب لیست حقوق"
                    value={v.selectedRunId || ""}
                    onValueChange={(val) => v.setSelectedRunId(val)}
                    options={v.runs.map((r) => ({
                      value: r.id,
                      label: `${r.title} (${monthNames[r.month - 1]} ${persian(r.year)})`,
                    }))}
                  />
                </div>
              </div>
              <div className="flex items-center gap-2">
                {currentRun?.rate_status === "unverified_period_rates" && (
                  <span className="inline-flex items-center gap-1 rounded bg-warning-soft px-2.5 py-1 text-xs font-medium text-warning">
                    بر اساس جدول ۱۴۰۳ (نرخ دوره بررسی شود)
                  </span>
                )}
                {currentRun?.slips?.some((s) => Number(s.net_pay || 0) <= 0 || (!Number(s.work_days || 0) && !Number(s.work_hours || 0))) && (
                  <span className="inline-flex items-center gap-1 rounded bg-warning-soft px-2.5 py-1 text-xs font-medium text-warning">
                    برخی فیش‌ها کارکرد یا خالص صفر دارند (داده ناقص)
                  </span>
                )}
                {currentRun?.status === "posted" ? (
                  <span className="inline-flex items-center gap-1 rounded bg-success-soft px-2.5 py-1 text-xs font-medium text-success">
                    <CheckCircleIcon size={16} weight="fill" /> سند شناسایی حقوق ثبت شده
                  </span>
                ) : currentRun?.status === "approved" ? (
                  <span className="inline-flex items-center gap-1 rounded bg-primary-soft px-2.5 py-1 text-xs font-medium text-primary">
                    <CheckCircleIcon size={16} /> پیش‌نویس سند ایجاد شده
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 rounded bg-warning-soft px-2.5 py-1 text-xs font-medium text-warning">
                    <ClockIcon size={16} /> محاسبه‌شده (پیش‌نویس)
                  </span>
                )}
              </div>
            </div>
          </Panel>

          {/* کارت‌های خلاصه مالی لیست حقوق */}
          {currentRun && (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
              <div className="rounded-panel border border-border bg-surface p-4">
                <div className="flex items-center gap-2 text-xs text-muted mb-1">
                  <WalletIcon size={16} className="text-primary" /> ناخالص کل مزایا
                </div>
                <div className="text-xl font-semibold text-foreground">
                  {amount(currentRun.total_gross, v.workspace.unit)}
                </div>
              </div>
              <div className="rounded-panel border border-border bg-surface p-4">
                <div className="flex items-center gap-2 text-xs text-muted mb-1">
                  <ShieldCheckIcon size={16} className="text-analytical" /> بیمه کارمند (۷٪)
                </div>
                <div className="text-xl font-semibold text-foreground">
                  {amount(currentRun.total_employee_insurance, v.workspace.unit)}
                </div>
              </div>
              <div className="rounded-panel border border-border bg-surface p-4">
                <div className="flex items-center gap-2 text-xs text-muted mb-1">
                  <ShieldCheckIcon size={16} className="text-analytical" aria-hidden /> بیمه کارفرما (۲۳٪)
                </div>
                <div className="text-xl font-semibold text-foreground">
                  {amount(currentRun.total_employer_insurance, v.workspace.unit)}
                </div>
              </div>
              <div className="rounded-panel border border-border bg-surface p-4">
                <div className="flex items-center gap-2 text-xs text-muted mb-1">
                  <ReceiptIcon size={16} className="text-warning" /> مالیات حقوق (م ۸۴)
                </div>
                <div className="text-xl font-semibold text-foreground">
                  {amount(currentRun.total_tax, v.workspace.unit)}
                </div>
              </div>
              <div className="rounded-panel border border-primary/20 bg-primary-soft/40 p-4">
                <div className="flex items-center gap-2 text-xs font-medium text-primary mb-1">
                  <WalletIcon size={16} className="text-primary" /> خالص کل پرداختنی
                </div>
                <div className="text-xl font-bold text-primary">
                  {amount(currentRun.total_net, v.workspace.unit)}
                </div>
              </div>
            </div>
          )}

          {/* جدول فیش‌ها و کارکرد ماهانه پرسنل */}
          <Panel title={`ریز فیش‌های حقوق ${currentRun?.title || ""}`}>
            {v.runLoading ? (
              <LoadingState label="در حال دریافت فیش‌ها..." />
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>کد پرسنلی</TableHead>
                    <TableHead>نام کارمند</TableHead>
                    <TableHead>کارکرد (روز/ساعت)</TableHead>
                    <TableHead>اضافه‌کار</TableHead>
                    <TableHead>ناخالص مزایا</TableHead>
                    <TableHead>بیمه کارمند</TableHead>
                    <TableHead>مالیات</TableHead>
                    <TableHead>کسورات متفرقه</TableHead>
                    <TableHead className="font-semibold text-primary">خالص دریافتی ({v.workspace.unit === "IRR" ? "ریال" : "تومان"})</TableHead>
                    <TableHead className="text-end">عملیات</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {currentRun?.slips && currentRun.slips.length > 0 ? (
                    currentRun.slips.map((slip) => (
                      <TableRow key={slip.id}>
                        <TableRowHeader>
                          <span dir="ltr" className="font-mono">{slip.employee_code}</span>
                        </TableRowHeader>
                        <TableCell className="font-medium">
                          {slip.employee_name}
                          {Boolean(slip.applied_exemptions?.art_56_veteran_tax_exempt) && (
                            <span className="ms-2 rounded bg-primary-soft px-1 text-[10px] text-primary">ایثارگر</span>
                          )}
                          {Boolean(slip.applied_exemptions?.foreign_national_no_unemployment_insurance) && (
                            <span className="ms-2 rounded bg-warning-soft px-1 text-[10px] text-warning">اتباع</span>
                          )}
                        </TableCell>
                        <TableCell>
                          {Number(slip.work_hours) > 0
                            ? `${persian(slip.work_hours)} ساعت`
                            : `${persian(slip.work_days)} روز`}
                        </TableCell>
                        <TableCell>
                          {Number(slip.overtime_hours) > 0 ? `${persian(slip.overtime_hours)} ساعت` : "—"}
                        </TableCell>
                        <TableCell>{amount(slip.gross_pay, v.workspace.unit)}</TableCell>
                        <TableCell>{amount(slip.employee_insurance, v.workspace.unit)}</TableCell>
                        <TableCell>{amount(slip.payroll_tax, v.workspace.unit)}</TableCell>
                        <TableCell>
                          {amount(
                            String(BigInt(slip.advance_payment || 0) + BigInt(slip.loan_installment || 0) + BigInt(slip.other_deductions || 0)),
                            v.workspace.unit,
                          )}
                        </TableCell>
                        <TableCell className="font-bold text-primary">
                          {amount(slip.net_pay, v.workspace.unit)}
                        </TableCell>
                        <TableCell className="text-end">
                          <TableRowActions label={`عملیات ${slip.employee_name}`}>
                            {v.canPrepare && currentRun.status === "calculated" && (
                              <TableRowAction
                                onClick={() => v.openEditSlip(slip)}
                                title="ثبت کارکرد / کسورات"
                                icon={<PencilSimpleIcon size={16} />}
                              >
                                ثبت کارکرد / کسورات
                              </TableRowAction>
                            )}
                            {v.canPrepare && currentRun.status === "calculated" && (
                              <TableRowAction
                                onClick={() => v.setArrearsSlip(slip)}
                                title="اعمال مابهالتفاوت حقوق معوق"
                                icon={<CalculatorIcon size={16} />}
                              >
                                اعمال مابهالتفاوت حقوق معوق
                              </TableRowAction>
                            )}
                            <TableRowAction
                              onClick={() => v.setSettlementEmployeeId(slip.employee_id)}
                              title="محاسبه تسویه، عیدی و سنوات"
                              icon={<CalculatorIcon size={16} />}
                            >
                              محاسبه تسویه، عیدی و سنوات
                            </TableRowAction>
                            <TableRowAction
                              onClick={() => v.downloadRunFile(`slips/${slip.id}/payslip.pdf`)}
                              title="دانلود فیش PDF"
                              icon={<DownloadSimpleIcon size={16} />}
                            >
                              دانلود فیش PDF
                            </TableRowAction>
                            <TableRowAction
                              onClick={() => v.setViewingSlip(slip)}
                              title="مشاهده فیش حقوقی"
                              icon={<EyeIcon size={16} />}
                            >
                              مشاهده فیش حقوقی
                            </TableRowAction>
                          </TableRowActions>
                        </TableCell>
                      </TableRow>
                    ))
                  ) : (
                    <TableEmptyCell
                      colSpan={10}
                      title="هیچ فیشی در این لیست وجود ندارد؛ ابتدا کارمندان و قراردادها را در بخش تنظیمات تعریف کنید."
                    />
                  )}
                </TableBody>
              </Table>
            )}
          </Panel>
        </div>
      )}

      {/* مودال ایجاد لیست حقوق جدید */}
      <Drawer
        open={v.canPrepare && v.createOpen}
        onOpenChange={(open) => !open && v.setCreateOpen(false)}
        title="ایجاد لیست حقوق و دستمزد جدید"
        footer={
          <div className="flex w-full flex-wrap justify-end gap-2">
            <Button variant="secondary" onClick={() => v.setCreateOpen(false)}>انصراف</Button>
            <Button variant="primary" busy={v.command.busy} className="w-full" onClick={v.handleCreateRun}>
              ایجاد و محاسبه فیش‌ها
            </Button>
          </div>
        }
      >
        <div className="space-y-4 py-2">
          <Field id="run-title" label="عنوان لیست حقوق">
            <Input
              value={v.createForm.title}
              onChange={(e) => v.setCreateForm({ ...v.createForm, title: e.target.value })}
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field id="run-year" label="سال">
              <Input
                type="number"
                id="run-year"
                value={v.createForm.year || ""}
                onChange={(e) => v.setCreateForm({ ...v.createForm, year: Number(e.target.value) })}
              />
            </Field>
            <Field id="run-month" label="ماه">
              <Select
                value={String(v.createForm.month)}
                onValueChange={(val) => v.setCreateForm({ ...v.createForm, month: Number(val) })}
                options={monthNames.map((name, i) => ({
                  value: String(i + 1),
                  label: name,
                }))}
              />
            </Field>
          </div>
          <Field id="run-calc-date" label="تاریخ محاسبه و صدور">
            <PersianDatePicker id="run-calc-date"
              value={v.createForm.calculation_date}
              onChange={(value) => v.setCreateForm({ ...v.createForm, calculation_date: value })}
            />
          </Field>
        </div>
      </Drawer>

      <Drawer
        open={v.canPrepare && v.draftOpen}
        onOpenChange={(open) => !open && v.closeDraft()}
        title="حساب‌های سند حقوق"
        footer={<Button className="w-full" onClick={v.handleCreateDraft} disabled={!v.canCreateDraft} busy={v.command.busy}>تهیه پیش‌نویس</Button>}
      >
        {v.accountsLoading ? <LoadingState /> : v.accountsError ? <ErrorState message={v.accountsError} /> : (
          <div className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-3 rounded-control border border-border/70 bg-canvas/40 p-3">
                <h4 className="text-xs font-medium text-muted">اقلام بدهکار</h4>
                {v.roles.filter((r) => r.side === "debit").map((role) => (
                  <Field key={role.key} id={`payroll-account-${role.key}`} label={role.label}>
                    <Select id={`payroll-account-${role.key}`} searchable value={v.draftAccounts[role.key] ?? ""}
                      options={v.accountOptions} onValueChange={(value) => v.setDraftAccount(role.key, value)} {...ENTITY_CREATE_PROPS.account} />
                  </Field>
                ))}
              </div>
              <div className="space-y-3 rounded-control border border-border/70 bg-canvas/40 p-3">
                <h4 className="text-xs font-medium text-muted">اقلام بستانکار</h4>
                {v.roles.filter((r) => r.side === "credit").map((role) => (
                  <Field key={role.key} id={`payroll-account-${role.key}`} label={role.label}>
                    <Select id={`payroll-account-${role.key}`} searchable value={v.draftAccounts[role.key] ?? ""}
                      options={v.accountOptions} onValueChange={(value) => v.setDraftAccount(role.key, value)} {...ENTITY_CREATE_PROPS.account} />
                  </Field>
                ))}
              </div>
            </div>
            {v.command.error && <p role="alert" className="text-sm text-danger">{v.command.error.message}</p>}
          </div>
        )}
      </Drawer>

      <Drawer
        open={v.canPrepare && v.paymentDraftOpen}
        onOpenChange={(open) => !open && v.closePaymentDraft()}
        title="ایجاد پیش‌نویس سند پرداخت حقوق"
        footer={
          <Button
            className="w-full"
            onClick={v.handleCreatePaymentDraft}
            disabled={!v.canCreatePaymentDraft}
            busy={v.command.busy}
          >
            ثبت پیش‌نویس پرداخت حقوق
          </Button>
        }
      >
        {v.accountsLoading ? <LoadingState /> : v.accountsError ? <ErrorState message={v.accountsError} /> : (
          <div className="space-y-4">
            <Field id="pay-draft-date" label="تاریخ پرداخت" required>
              <PersianDatePicker
                id="pay-draft-date"
                value={v.paymentForm.date}
                onChange={(date) => v.setPaymentForm({ ...v.paymentForm, date })}
              />
            </Field>
            <Field id="pay-draft-bank" label="حساب بانک / خزانه پرداخت‌کننده" required>
              <Select
                id="pay-draft-bank"
                searchable
                value={v.paymentForm.bank_account_id}
                options={v.accountOptions}
                {...ENTITY_CREATE_PROPS.account}
                onValueChange={(bank_account_id) =>
                  v.setPaymentForm({ ...v.paymentForm, bank_account_id })
                }
              />
            </Field>
            <Field id="pay-draft-payable" label="حساب حقوق پرداختنی (بدهکار)" required>
              <Select
                id="pay-draft-payable"
                searchable
                value={v.paymentForm.payroll_payable_account_id}
                options={v.accountOptions}
                {...ENTITY_CREATE_PROPS.account}
                onValueChange={(payroll_payable_account_id) =>
                  v.setPaymentForm({ ...v.paymentForm, payroll_payable_account_id })
                }
              />
            </Field>
            <Field id="pay-draft-desc" label="شرح پرداخت">
              <Input
                id="pay-draft-desc"
                value={v.paymentForm.description}
                onChange={(e) => v.setPaymentForm({ ...v.paymentForm, description: e.target.value })}
              />
            </Field>
            {v.command.error && <p role="alert" className="text-sm text-danger">{v.command.error.message}</p>}
          </div>
        )}
      </Drawer>

      <Drawer
        open={v.accrualOpen}
        onOpenChange={(open) => !open && v.closeAccrualDraft()}
        title="پیشنویس سند ذخیره عیدی، سنوات و مرخصی"
        footer={
          <Button
            className="w-full"
            onClick={v.handleCreateAccrualDraft}
            disabled={!v.canCreateAccrualDraft || !v.accrualPreview.data || Number(v.accrualPreview.data.total) <= 0}
            busy={v.command.busy}
          >
            ثبت پیشنویس ذخیره
          </Button>
        }
      >
        {v.accountsLoading ? <LoadingState /> : v.accountsError ? <ErrorState message={v.accountsError} /> : (
          <div className="space-y-4">
            <Field id="accrual-date" label="تاریخ سند" required>
              <PersianDatePicker
                id="accrual-date"
                value={v.accrualForm.date}
                onChange={(date) => v.setAccrualForm({ ...v.accrualForm, date })}
              />
            </Field>
            <Field id="accrual-expense" label="حساب هزینه عیدی و سنوات (بدهکار)" required>
              <Select
                id="accrual-expense"
                searchable
                value={v.accrualForm.settlement_expense_account_id}
                options={v.accountOptions}
                {...ENTITY_CREATE_PROPS.account}
                onValueChange={(settlement_expense_account_id) =>
                  v.setAccrualForm({ ...v.accrualForm, settlement_expense_account_id })
                }
              />
            </Field>
            <Field id="accrual-provision" label="حساب ذخیره مزایای پایان کار (بستانکار)" required>
              <Select
                id="accrual-provision"
                searchable
                value={v.accrualForm.benefits_provision_account_id}
                options={v.accountOptions}
                {...ENTITY_CREATE_PROPS.account}
                onValueChange={(benefits_provision_account_id) =>
                  v.setAccrualForm({ ...v.accrualForm, benefits_provision_account_id })
                }
              />
            </Field>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={v.accrualForm.include_leave}
                onChange={(e) => v.setAccrualForm({ ...v.accrualForm, include_leave: e.target.checked })}
              />
              ذخیره مرخصی استفادهنشده هم محاسبه شود
            </label>
            {v.accrualPreview.loading ? (
              <LoadingState label="در حال محاسبه ذخیره..." />
            ) : v.accrualPreview.error ? (
              <ErrorState message={v.accrualPreview.error.message} />
            ) : v.accrualPreview.data ? (
              <div className="space-y-1 text-sm">
                <div className="flex justify-between"><span>عیدی:</span><span>{amount(v.accrualPreview.data.totals.eydi, v.workspace.unit)}</span></div>
                <div className="flex justify-between"><span>سنوات:</span><span>{amount(v.accrualPreview.data.totals.sanavat, v.workspace.unit)}</span></div>
                {v.accrualForm.include_leave && (
                  <div className="flex justify-between"><span>مرخصی:</span><span>{amount(v.accrualPreview.data.totals.leave, v.workspace.unit)}</span></div>
                )}
                <div className="flex justify-between font-semibold text-primary"><span>جمع ذخیره:</span><span>{amount(v.accrualPreview.data.total, v.workspace.unit)}</span></div>
                <div className="text-xs text-muted">{persian(v.accrualPreview.data.items.length)} نفر</div>
              </div>
            ) : null}
            {v.command.error && <p role="alert" className="text-sm text-danger">{v.command.error.message}</p>}
          </div>
        )}
      </Drawer>

      <SlipArrearsDrawer
        key={v.arrearsSlip?.id ?? "closed"}
        runId={v.selectedRunId}
        slip={v.arrearsSlip}
        onClose={() => v.setArrearsSlip(null)}
        onApplied={v.refreshRun}
      />

      {/* مودال ویرایش کارکرد و کسورات کارمند */}
      <Drawer
        open={v.canPrepare && !!v.editingSlip}
        onOpenChange={(open) => !open && v.closeEditSlip()}
        title={`ثبت کارکرد و کسورات: ${v.editingSlip?.employee_name || ""}`}
        footer={
          <div className="flex w-full flex-wrap justify-end gap-2">
            <Button variant="secondary" onClick={v.closeEditSlip}>انصراف</Button>
            <Button variant="primary" busy={v.command.busy} className="w-full" onClick={v.handleSaveSlipTimesheet}>
              محاسبه و ذخیره
            </Button>
          </div>
        }
        className="max-w-lg"
      >
        <div className="space-y-4 py-2">
          <div className="grid grid-cols-2 gap-3">
            <Field id="edit-work-days" label="روزهای کارکرد (از ۳۰ یا ۳۱)">
              <Input
                type="number"
                step="0.5"
                value={v.slipForm.work_days}
                onChange={(e) => v.setSlipForm({ ...v.slipForm, work_days: e.target.value })}
              />
            </Field>
            <Field id="edit-work-hours" label="ساعات کارکرد (پاره‌وقت/ساعتی)">
              <Input
                type="number"
                value={v.slipForm.work_hours}
                onChange={(e) => v.setSlipForm({ ...v.slipForm, work_hours: e.target.value })}
              />
            </Field>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Field id="edit-overtime" label="ساعات اضافه‌کاری (ضریب ۱.۴)">
              <Input
                type="number"
                value={v.slipForm.overtime_hours}
                onChange={(e) => v.setSlipForm({ ...v.slipForm, overtime_hours: e.target.value })}
              />
            </Field>
            <Field id="edit-bonus" label="پاداش اختیاری (ریال)">
              <AmountInput
                value={v.slipForm.bonus_amount}
                onValueChange={(val: string) => v.setSlipForm({ ...v.slipForm, bonus_amount: val })}
              />
            </Field>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <Field id="edit-night-hours" label="ساعات کار شب (۳۵٪ اضافه)">
              <Input
                type="number"
                min="0"
                value={v.slipForm.night_work_hours}
                onChange={(e) => v.setSlipForm({ ...v.slipForm, night_work_hours: e.target.value })}
              />
            </Field>
            <Field id="edit-holiday-hours" label="ساعات کار در تعطیل (ضریب ۱.۴)">
              <Input
                type="number"
                min="0"
                value={v.slipForm.holiday_work_hours}
                onChange={(e) => v.setSlipForm({ ...v.slipForm, holiday_work_hours: e.target.value })}
              />
            </Field>
            <Field id="edit-absence-hours" label="ساعات غیبت/تأخیر (کسر از پایه)">
              <Input
                type="number"
                min="0"
                value={v.slipForm.absence_hours}
                onChange={(e) => v.setSlipForm({ ...v.slipForm, absence_hours: e.target.value })}
              />
            </Field>
          </div>

          <Field id="edit-shift-type" label="نوبتکاری (ماده ۵۵)">
            <Select
              value={v.slipForm.shift_type}
              onValueChange={(val) => v.setSlipForm({ ...v.slipForm, shift_type: val as PayrollShiftType })}
              options={SHIFT_TYPE_OPTIONS}
            />
          </Field>

          <div className="grid grid-cols-3 gap-3">
            <Field id="edit-advance" label="مساعده (ریال)">
              <AmountInput
                value={v.slipForm.advance_payment}
                onValueChange={(val: string) => v.setSlipForm({ ...v.slipForm, advance_payment: val })}
              />
            </Field>
            <Field id="edit-loan" label="قسط وام (ریال)">
              <AmountInput
                value={v.slipForm.loan_installment}
                onValueChange={(val: string) => v.setSlipForm({ ...v.slipForm, loan_installment: val })}
              />
            </Field>
            <Field id="edit-other" label="سایر کسورات (ریال)">
              <AmountInput
                value={v.slipForm.other_deductions}
                onValueChange={(val: string) => v.setSlipForm({ ...v.slipForm, other_deductions: val })}
              />
            </Field>
          </div>
        </div>
      </Drawer>

      {/* مودال مشاهده فیش حقوقی کامل */}
      <Drawer
        open={!!v.viewingSlip}
        onOpenChange={(open) => !open && v.setViewingSlip(null)}
        title="فیش حقوق و دستمزد کارمند"
        footer={
          <div className="flex justify-end">
            <Button variant="secondary" onClick={() => v.setViewingSlip(null)}>بستن</Button>
          </div>
        }
        className="max-w-xl"
      >
        {v.viewingSlip && (
          <div className="space-y-4 py-2">
            {/* سربرگ مشخصات */}
            <div className="grid grid-cols-2 gap-3 rounded-panel bg-canvas p-3 text-xs">
              <div><span className="text-muted">کد پرسنلی:</span> <span className="font-mono font-medium">{v.viewingSlip.employee_code}</span></div>
              <div><span className="text-muted">نام:</span> <span className="font-medium">{v.viewingSlip.employee_name}</span></div>
              <div><span className="text-muted">سمت:</span> <span>{v.viewingSlip.job_title || "—"}</span></div>
              <div><span className="text-muted">کارکرد:</span> <span>{persian(v.viewingSlip.work_days)} روز / {persian(v.viewingSlip.overtime_hours)} ساعت اضافه‌کار</span></div>
            </div>

            {/* ریز اقلام در دو ستون: مزایا و کسورات */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {/* ستون مزایا */}
              <div className="rounded-panel border border-border p-3 space-y-2">
                <div className="text-xs font-semibold text-success border-b border-border pb-1">اقلام پرداختی و مزایا</div>
                <div className="flex justify-between text-xs"><span>حقوق پایه:</span> <span>{amount(v.viewingSlip.base_pay, v.workspace.unit)}</span></div>
                <div className="flex justify-between text-xs"><span>حق مسکن:</span> <span>{amount(v.viewingSlip.housing_pay, v.workspace.unit)}</span></div>
                <div className="flex justify-between text-xs"><span>بن خواروبار:</span> <span>{amount(v.viewingSlip.grocery_pay, v.workspace.unit)}</span></div>
                <div className="flex justify-between text-xs"><span>حق تأهل:</span> <span>{amount(v.viewingSlip.marital_pay, v.workspace.unit)}</span></div>
                <div className="flex justify-between text-xs"><span>حق اولاد:</span> <span>{amount(v.viewingSlip.child_pay, v.workspace.unit)}</span></div>
                <div className="flex justify-between text-xs"><span>پایه سنوات:</span> <span>{amount(v.viewingSlip.tenure_pay, v.workspace.unit)}</span></div>
                <div className="flex justify-between text-xs"><span>اضافه‌کاری:</span> <span>{amount(v.viewingSlip.overtime_pay, v.workspace.unit)}</span></div>
                {Number(v.viewingSlip.night_work_pay ?? 0) > 0 && (
                  <div className="flex justify-between text-xs"><span>شبکاری:</span> <span>{amount(v.viewingSlip.night_work_pay ?? "0", v.workspace.unit)}</span></div>
                )}
                {Number(v.viewingSlip.holiday_work_pay ?? 0) > 0 && (
                  <div className="flex justify-between text-xs"><span>تعطیلکاری:</span> <span>{amount(v.viewingSlip.holiday_work_pay ?? "0", v.workspace.unit)}</span></div>
                )}
                {Number(v.viewingSlip.shift_pay ?? 0) > 0 && (
                  <div className="flex justify-between text-xs"><span>نوبتکاری:</span> <span>{amount(v.viewingSlip.shift_pay ?? "0", v.workspace.unit)}</span></div>
                )}
                {Number(v.viewingSlip.absence_deduction ?? 0) > 0 && (
                  <div className="flex justify-between text-xs text-danger"><span>کسر غیبت ساعتی:</span> <span>−{amount(v.viewingSlip.absence_deduction ?? "0", v.workspace.unit)}</span></div>
                )}
                {Number(v.viewingSlip.bonus_amount) > 0 && (
                  <div className="flex justify-between text-xs"><span>پاداش:</span> <span>{amount(v.viewingSlip.bonus_amount, v.workspace.unit)}</span></div>
                )}
                <div className="flex justify-between text-xs font-bold pt-2 border-t border-border text-success">
                  <span>جمع ناخالص مزایا:</span>
                  <span>{amount(v.viewingSlip.gross_pay, v.workspace.unit)}</span>
                </div>
              </div>

              {/* ستون کسورات */}
              <div className="rounded-panel border border-border p-3 space-y-2">
                <div className="text-xs font-semibold text-danger border-b border-border pb-1">کسورات قانونی و اختیاری</div>
                <div className="flex justify-between text-xs"><span>بیمه سهم کارمند (۷٪):</span> <span>{amount(v.viewingSlip.employee_insurance, v.workspace.unit)}</span></div>
                <div className="flex justify-between text-xs"><span>مالیات حقوق (ماده ۸۴):</span> <span>{amount(v.viewingSlip.payroll_tax, v.workspace.unit)}</span></div>
                {Number(v.viewingSlip.advance_payment) > 0 && (
                  <div className="flex justify-between text-xs"><span>مساعده:</span> <span>{amount(v.viewingSlip.advance_payment, v.workspace.unit)}</span></div>
                )}
                {Number(v.viewingSlip.loan_installment) > 0 && (
                  <div className="flex justify-between text-xs"><span>قسط وام:</span> <span>{amount(v.viewingSlip.loan_installment, v.workspace.unit)}</span></div>
                )}
                {Number(v.viewingSlip.other_deductions) > 0 && (
                  <div className="flex justify-between text-xs"><span>سایر کسورات:</span> <span>{amount(v.viewingSlip.other_deductions, v.workspace.unit)}</span></div>
                )}
                <div className="flex justify-between text-xs font-bold pt-2 border-t border-border text-danger">
                  <span>جمع کل کسورات:</span>
                  <span>{amount(v.viewingSlip.total_deductions, v.workspace.unit)}</span>
                </div>
              </div>
            </div>

            {/* بخش سهم کارفرما و خالص پرداختی */}
            <div className="flex justify-between items-center rounded-panel bg-primary-soft/60 p-4 border border-primary/20">
              <div>
                <div className="text-xs text-muted">بیمه سهم کارفرما (۲۳٪ یا ۲۰٪): {amount(v.viewingSlip.employer_insurance, v.workspace.unit)}</div>
                <div className="text-sm font-bold text-primary mt-1">خالص پرداختنی به کارمند:</div>
              </div>
              <div className="text-2xl font-bold text-primary">
                {amount(v.viewingSlip.net_pay, v.workspace.unit)}
              </div>
            </div>
          </div>
        )}
      </Drawer>

      {/* مودال ورود کارکرد ماهانه دسته‌جمعی پرسنل */}
      <Drawer
        open={v.canPrepare && v.attendanceOpen}
        onOpenChange={(open) => !open && v.setAttendanceOpen(false)}
        title="ثبت و ویرایش کارکرد ماهانه پرسنل"
        footer={
          <div className="flex w-full flex-wrap justify-end gap-2">
            <Button variant="secondary" onClick={() => v.setAttendanceOpen(false)}>انصراف</Button>
            <Button variant="primary" busy={v.command.busy} className="w-full" onClick={v.handleSaveBatchAttendance}>
              ذخیره کارکردها و محاسبه مجدد فیش‌ها
            </Button>
          </div>
        }
        className="max-w-4xl"
      >
        <div className="space-y-4 py-2">
          <div className="max-h-[60vh] overflow-y-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>پرسنل</TableHead>
                  <TableHead>کارکرد (روز)</TableHead>
                  <TableHead>کارکرد (ساعت)</TableHead>
                  <TableHead>اضافه‌کار (ساعت)</TableHead>
                  <TableHead>غیبت (روز)</TableHead>
                  <TableHead>پاداش اختیاری (ریال)</TableHead>
                  <TableHead>مساعده (ریال)</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {v.batchAttendance.map((row, idx) => (
                  <TableRow key={row.employee_id}>
                    <TableRowHeader>
                      <div className="font-medium text-xs">{row.employee_name}</div>
                      <div className="text-[10px] font-mono text-muted">{row.employee_code}</div>
                    </TableRowHeader>
                    <TableCell>
                      <Input
                        type="number"
                        aria-label={`روز کارکرد ${row.employee_name}`}
                        placeholder="روز"
                        className="w-20 text-center"
                        value={row.work_days}
                        onChange={(e) => {
                          const updated = [...v.batchAttendance];
                          updated[idx] = { ...updated[idx], work_days: e.target.value };
                          v.setBatchAttendance(updated);
                        }}
                      />
                    </TableCell>
                    <TableCell>
                      <Input
                        type="number"
                        aria-label={`ساعت کارکرد ${row.employee_name}`}
                        placeholder="ساعت"
                        className="w-20 text-center"
                        value={row.work_hours}
                        onChange={(e) => {
                          const updated = [...v.batchAttendance];
                          updated[idx] = { ...updated[idx], work_hours: e.target.value };
                          v.setBatchAttendance(updated);
                        }}
                      />
                    </TableCell>
                    <TableCell>
                      <Input
                        type="number"
                        aria-label={`ساعت اضافه‌کاری ${row.employee_name}`}
                        placeholder="اضافه‌کار"
                        className="w-20 text-center"
                        value={row.overtime_hours}
                        onChange={(e) => {
                          const updated = [...v.batchAttendance];
                          updated[idx] = { ...updated[idx], overtime_hours: e.target.value };
                          v.setBatchAttendance(updated);
                        }}
                      />
                    </TableCell>
                    <TableCell>
                      <Input
                        type="number"
                        aria-label={`روز غیبت ${row.employee_name}`}
                        placeholder="غیبت"
                        className="w-20 text-center"
                        value={row.absence_days}
                        onChange={(e) => {
                          const updated = [...v.batchAttendance];
                          updated[idx] = { ...updated[idx], absence_days: e.target.value };
                          v.setBatchAttendance(updated);
                        }}
                      />
                    </TableCell>
                    <TableCell>
                      <AmountInput
                        aria-label={`پاداش ${row.employee_name}`}
                        placeholder="پاداش (ریال)"
                        className="w-28 text-center"
                        value={row.bonus_amount}
                        onValueChange={(val: string) => {
                          const updated = [...v.batchAttendance];
                          updated[idx] = { ...updated[idx], bonus_amount: val };
                          v.setBatchAttendance(updated);
                        }}
                      />
                    </TableCell>
                    <TableCell>
                      <AmountInput
                        aria-label={`مساعده ${row.employee_name}`}
                        placeholder="مساعده (ریال)"
                        className="w-28 text-center"
                        value={row.advance_payment}
                        onValueChange={(val: string) => {
                          const updated = [...v.batchAttendance];
                          updated[idx] = { ...updated[idx], advance_payment: val };
                          v.setBatchAttendance(updated);
                        }}
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </div>
      </Drawer>

      {/* مودال لیست و فایل‌های دیسکت بیمه تامین اجتماعی */}
      <Drawer
        open={v.insuranceDiskOpen}
        onOpenChange={(open) => !open && v.setInsuranceDiskOpen(false)}
        title="لیست و دیسکت بیمه تامین اجتماعی"
        footer={
          <div className="flex flex-wrap justify-between items-center w-full gap-2">
            <div className="flex flex-wrap gap-2">
              {v.workspace.company && v.selectedRunId && v.insuranceDiskData ? (
                <a
                  href={`/api/v1/companies/${v.workspace.company.id}/payroll/runs/${v.selectedRunId}/insurance-disk.zip`}
                  download
                  className={buttonClass("primary")}
                >
                  <DownloadSimpleIcon size={16} aria-hidden />
                  دانلود زیپ دیسکت رسمی (DBF)
                </a>
              ) : (
                <Button variant="primary" disabled>
                  <DownloadSimpleIcon size={16} aria-hidden />
                  دانلود زیپ دیسکت رسمی (DBF)
                </Button>
              )}
              <Button
                variant="secondary"
                onClick={() => {
                  if (v.insuranceDiskData?.dskkar00) {
                    downloadFile("DSKKAR00.TXT", v.insuranceDiskData.dskkar00);
                  }
                }}
                disabled={!v.insuranceDiskData}
              >
                <DownloadSimpleIcon size={16} aria-hidden />
                DSKKAR00.TXT
              </Button>
              <Button
                variant="secondary"
                onClick={() => {
                  if (v.insuranceDiskData?.dskwor00) {
                    downloadFile("DSKWOR00.TXT", v.insuranceDiskData.dskwor00);
                  }
                }}
                disabled={!v.insuranceDiskData}
              >
                <DownloadSimpleIcon size={16} aria-hidden />
                DSKWOR00.TXT
              </Button>
            </div>
            <Button variant="secondary" onClick={() => v.setInsuranceDiskOpen(false)}>بستن</Button>
          </div>
        }
        className="max-w-4xl"
      >
        <div className="space-y-4 py-2">
          {v.insuranceDiskLoading ? (
            <LoadingState label="در حال آماده‌سازی دیسکت بیمه..." />
          ) : v.insuranceDiskData ? (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 rounded-panel bg-canvas p-3 text-xs">
                <div><span className="text-muted">تعداد بیمه‌شدگان:</span> <span className="font-semibold text-foreground">{persian(v.insuranceDiskData.summary.total_insured_employees)} نفر</span></div>
                <div><span className="text-muted">مجموع روزها:</span> <span className="font-semibold text-foreground">{persian(v.insuranceDiskData.summary.total_days_worked)} روز</span></div>
                <div><span className="text-muted">بیمه سهم کارمند (۷٪):</span> <span className="font-semibold text-foreground">{amount(v.insuranceDiskData.summary.total_employee_share_7pct, v.workspace.unit)}</span></div>
                <div><span className="text-muted">بیمه سهم کارفرما (۲۳٪):</span> <span className="font-semibold text-foreground">{amount(v.insuranceDiskData.summary.total_employer_share_23pct, v.workspace.unit)}</span></div>
              </div>

              <div className="rounded-panel border border-border p-3">
                <div className="flex justify-between items-center mb-2">
                  <span className="text-xs font-semibold text-foreground">فهرست بیمه‌شدگان ماه:</span>
                  <span className="text-xs text-primary font-medium">مجموع حق بیمه: {amount(v.insuranceDiskData.summary.total_insurance_payable, v.workspace.unit)}</span>
                </div>
                <div className="max-h-64 overflow-y-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>ردیف</TableHead>
                        <TableHead>کد پرسنلی</TableHead>
                        <TableHead>نام و نام‌خانوادگی</TableHead>
                        <TableHead>کد ملی</TableHead>
                        <TableHead>شماره بیمه</TableHead>
                        <TableHead>کارکرد</TableHead>
                        <TableHead>دستمزد مشمول</TableHead>
                        <TableHead>سهم ۷٪</TableHead>
                        <TableHead>سهم ۲۳٪</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {v.insuranceDiskData.rows.map((r) => (
                        <TableRow key={r.row_number}>
                          <TableCell>{persian(r.row_number)}</TableCell>
                          <TableCell className="font-mono">{r.employee_code}</TableCell>
                          <TableCell className="font-medium">{r.employee_name}</TableCell>
                          <TableCell className="font-mono">{r.national_id}</TableCell>
                          <TableCell className="font-mono">{r.insurance_number}</TableCell>
                          <TableCell>{persian(r.days_worked)} روز</TableCell>
                          <TableCell>{amount(r.insured_earnings, v.workspace.unit)}</TableCell>
                          <TableCell>{amount(r.employee_insurance, v.workspace.unit)}</TableCell>
                          <TableCell>{amount(r.employer_insurance, v.workspace.unit)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </div>
            </>
          ) : null}
        </div>
      </Drawer>

      {/* مودال لیست مالیات حقوق سامانه ماده ۸۶ */}
      <Drawer
        open={v.taxDiskOpen}
        onOpenChange={(open) => !open && v.setTaxDiskOpen(false)}
        title="لیست مالیات حقوق و دستمزد"
        footer={
          <div className="flex justify-between items-center w-full gap-2">
            <div className="flex flex-wrap gap-2">
              {v.workspace.company && v.selectedRunId && v.taxDiskData ? (
                <a
                  href={`/api/v1/companies/${v.workspace.company.id}/payroll/runs/${v.selectedRunId}/tax-disk.zip`}
                  download
                  className={buttonClass("primary")}
                >
                  <DownloadSimpleIcon size={16} aria-hidden />
                  دانلود بسته مالیات (WK / WP / CSV)
                </a>
              ) : (
                <Button variant="primary" disabled>
                  <DownloadSimpleIcon size={16} aria-hidden />
                  دانلود بسته مالیات (WK / WP / CSV)
                </Button>
              )}
              <Button
                variant="secondary"
                onClick={() => {
                  if (v.taxDiskData?.tax_file) {
                    downloadFile(`TAX_PAYROLL_${v.taxDiskData.year}_${v.taxDiskData.month}.CSV`, v.taxDiskData.tax_file);
                  }
                }}
                disabled={!v.taxDiskData}
              >
                <DownloadSimpleIcon size={16} aria-hidden />
                دانلود CSV
              </Button>
            </div>
            <Button variant="secondary" onClick={() => v.setTaxDiskOpen(false)}>بستن</Button>
          </div>
        }
        className="max-w-4xl"
      >
        <div className="space-y-4 py-2">
          {v.taxDiskLoading ? (
            <LoadingState label="در حال آماده‌سازی لیست مالیات..." />
          ) : v.taxDiskData ? (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 rounded-panel bg-canvas p-3 text-xs">
                <div><span className="text-muted">تعداد پرسنل:</span> <span className="font-semibold text-foreground">{persian(v.taxDiskData.summary.total_employees)} نفر</span></div>
                <div><span className="text-muted">مجموع ناخالص پرداختی:</span> <span className="font-semibold text-foreground">{amount(v.taxDiskData.summary.total_gross_pay, v.workspace.unit)}</span></div>
                <div><span className="text-muted">درآمد مشمول مالیات:</span> <span className="font-semibold text-foreground">{amount(v.taxDiskData.summary.total_taxable_earnings, v.workspace.unit)}</span></div>
                <div><span className="text-muted">کل مالیات تکلیفی:</span> <span className="font-semibold text-primary">{amount(v.taxDiskData.summary.total_payroll_tax, v.workspace.unit)}</span></div>
              </div>

              <div className="rounded-panel border border-border p-3">
                <div className="max-h-64 overflow-y-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>ردیف</TableHead>
                        <TableHead>کد پرسنلی</TableHead>
                        <TableHead>نام و نام‌خانوادگی</TableHead>
                        <TableHead>کد ملی</TableHead>
                        <TableHead>نوع قرارداد</TableHead>
                        <TableHead>ناخالص مزایا</TableHead>
                        <TableHead>مشمول مالیات</TableHead>
                        <TableHead className="font-semibold text-primary">مالیات متعلقه</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {v.taxDiskData.rows.map((r) => (
                        <TableRow key={r.row_number}>
                          <TableCell>{persian(r.row_number)}</TableCell>
                          <TableCell className="font-mono">{r.employee_code}</TableCell>
                          <TableCell className="font-medium">{r.employee_name}</TableCell>
                          <TableCell className="font-mono">{r.national_id}</TableCell>
                          <TableCell>{r.contract_type === "honorarium" ? "حق‌الزحمه‌ای (۱۰٪)" : "عادی (ماده ۸۴)"}</TableCell>
                          <TableCell>{amount(r.gross_pay, v.workspace.unit)}</TableCell>
                          <TableCell>{amount(r.taxable_earnings, v.workspace.unit)}</TableCell>
                          <TableCell className="font-bold text-primary">{amount(r.payroll_tax, v.workspace.unit)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </div>
            </>
          ) : null}
        </div>
      </Drawer>

      {/* مودال محاسبه تسویه حساب، عیدی، سنوات و مانده مرخصی */}
      <Drawer
        open={!!v.settlementEmployeeId}
        onOpenChange={(open) => !open && v.setSettlementEmployeeId(null)}
        title="محاسبه تسویه حساب و مزایای پایان خدمت"
        footer={
          <div className="flex justify-end gap-2 w-full">
            <Button variant="secondary" onClick={() => v.setSettlementEmployeeId(null)}>بستن</Button>
          </div>
        }
        className="max-w-2xl"
      >
        <div className="space-y-5 py-2">
          {v.settlementLoading ? (
            <LoadingState label="در حال محاسبه تسویه حساب..." />
          ) : v.settlementData ? (
            <>
              {/* سربرگ مشخصات کارمند */}
              <div className="grid grid-cols-2 gap-3 rounded-panel bg-canvas p-3 text-xs">
                <div><span className="text-muted">کد پرسنلی:</span> <span className="font-mono font-medium">{v.settlementData.employee.employee_code}</span></div>
                <div><span className="text-muted">نام:</span> <span className="font-medium">{v.settlementData.employee.full_name}</span></div>
                <div><span className="text-muted">تاریخ استخدام:</span> <span>{displayDate(v.settlementData.employee.hire_date) || "—"}</span></div>
                <div><span className="text-muted">مدت خدمت کل:</span> <span className="font-medium">{persian(v.settlementData.settlement.days_worked)} روز ({persian(v.settlementData.settlement.years_worked)} سال)</span></div>
                <div><span className="text-muted">حقوق پایه آخرین قرارداد:</span> <span className="font-medium">{amount(v.settlementData.settlement.base_salary, v.workspace.unit)}</span></div>
                <div><span className="text-muted">مزد روزانه مبنا:</span> <span className="font-medium">{amount(v.settlementData.settlement.daily_wage, v.workspace.unit)}</span></div>
              </div>

              {/* کارت‌های محاسبات */}
              <div className="space-y-3">
                {/* ۱. عیدی و پاداش سالانه */}
                <div className="rounded-panel border border-border p-3.5 space-y-2">
                  <div className="flex justify-between items-center text-xs border-b border-border pb-1.5 font-semibold text-foreground">
                    <span>۱. عیدی و پاداش سالانه (قانون نحوه پرداخت عیدی مصوب ۱۳۷۰)</span>
                    <span className="font-bold text-success">{amount(v.settlementData.settlement.eydi_amount, v.workspace.unit)}</span>
                  </div>
                  <div className="text-[11px] text-muted space-y-1">
                    <div>کارکرد سال جاری: {persian(v.settlementData.settlement.days_worked_in_year)} روز از ۳۶۵ روز</div>
                    <div>سقف قانونی عیدی (۳ برابر حداقل دستمزد): {amount(v.settlementData.settlement.eydi_ceiling, v.workspace.unit)}</div>
                  </div>
                </div>

                {/* ۲. سنوات پایان خدمت */}
                <div className="rounded-panel border border-border p-3.5 space-y-2">
                  <div className="flex justify-between items-center text-xs border-b border-border pb-1.5 font-semibold text-foreground">
                    <span>۲. حق سنوات پایان خدمت (ماده ۲۴ قانون کار)</span>
                    <span className="font-bold text-analytical">{amount(v.settlementData.settlement.sanavat_amount, v.workspace.unit)}</span>
                  </div>
                </div>

                {/* ۳. تسویه مانده مرخصی */}
                <div className="rounded-panel border border-border p-3.5 space-y-2">
                  <div className="flex justify-between items-center text-xs border-b border-border pb-1.5 font-semibold text-foreground">
                    <span>۳. محاسبه و تسویه مانده مرخصی (ماده ۶۴ و ۶۶ قانون کار)</span>
                    <span className="font-bold text-warning">{amount(v.settlementData.settlement.leave_settlement_amount, v.workspace.unit)}</span>
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-[11px] text-muted">
                    <div>مرخصی متعلقه سال: {persian(v.settlementData.settlement.accrued_leave_days)} روز</div>
                    <div>مرخصی استفاده‌شده: {persian(v.settlementData.settlement.used_leave_days)} روز</div>
                    <div className="font-semibold text-foreground">مانده مرخصی: {persian(v.settlementData.settlement.remaining_leave_days)} روز</div>
                  </div>
                </div>

                {/* جمع کل تسویه */}
                <div className="flex justify-between items-center rounded-panel bg-primary-soft p-4 border border-primary/20">
                  <div>
                    <div className="text-sm font-bold text-primary mt-1">خالص قابل پرداخت:</div>
                  </div>
                  <div className="text-2xl font-bold text-primary">
                    {amount(v.settlementData.settlement.total_settlement, v.workspace.unit)}
                  </div>
                </div>
              </div>
            </>
          ) : null}
        </div>
      </Drawer>

      {/* مودال محاسبه معکوس حقوق */}
      <Drawer
        open={v.reverseOpen}
        onOpenChange={(open) => !open && v.setReverseOpen(false)}
        title="محاسبه معکوس حقوق و استخراج اقلام حکم"
        className="max-w-2xl"
      >
        <form onSubmit={v.handleReverseCalculate} className="space-y-4 py-2">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field id="rev-target-mode" label="مبنای محاسبه">
              <Select
                id="rev-target-mode"
                value={v.reverseForm.target_mode}
                onValueChange={(val) =>
                  v.setReverseForm({ ...v.reverseForm, target_mode: val as "net" | "gross" })
                }
                options={[
                  { value: "net", label: "خالص دریافتی (پرداختی به کارمند)" },
                  { value: "gross", label: "ناخالص حقوق و مزایا" },
                ]}
              />
            </Field>
            <Field id="rev-target-amount" label="مبلغ هدف (ریال)">
              <AmountInput
                id="rev-target-amount"
                value={v.reverseForm.target_amount}
                onValueChange={(val: string) => v.setReverseForm({ ...v.reverseForm, target_amount: val })}
                required
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Field id="rev-decomp-mode" label="نحوه سرشکن مابه‌التفاوت">
              <Select
                id="rev-decomp-mode"
                value={v.reverseForm.decomposition_mode}
                onValueChange={(val) =>
                  v.setReverseForm({
                    ...v.reverseForm,
                    decomposition_mode: val as "custom_allowances" | "base_salary",
                  })
                }
                options={[
                  { value: "custom_allowances", label: "حداقل دستمزد پایه + حق جذب/مزایای مستمر" },
                  { value: "base_salary", label: "افزایش حقوق پایه (با مزایای مصوب)" },
                ]}
              />
            </Field>
            <Field id="rev-marital" label="وضعیت تأهل">
              <Select
                id="rev-marital"
                value={v.reverseForm.marital_status}
                onValueChange={(val) =>
                  v.setReverseForm({ ...v.reverseForm, marital_status: val as "single" | "married" })
                }
                options={[
                  { value: "single", label: "مجرد" },
                  { value: "married", label: "متأهل" },
                ]}
              />
            </Field>
            <Field id="rev-children" label="تعداد فرزندان">
              <Input
                id="rev-children"
                type="number"
                min={0}
                max={20}
                value={v.reverseForm.children_count}
                onChange={(e) => v.setReverseForm({ ...v.reverseForm, children_count: e.target.value })}
              />
            </Field>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Field id="rev-work-days" label="روز کارکرد">
              <Input
                id="rev-work-days"
                type="number"
                min={1}
                max={31}
                value={v.reverseForm.work_days}
                onChange={(e) => v.setReverseForm({ ...v.reverseForm, work_days: e.target.value })}
              />
            </Field>
            <Field id="rev-overtime" label="ساعت اضافه‌کار">
              <Input
                id="rev-overtime"
                type="number"
                min={0}
                step="0.5"
                value={v.reverseForm.overtime_hours}
                onChange={(e) => v.setReverseForm({ ...v.reverseForm, overtime_hours: e.target.value })}
              />
            </Field>
            <Field id="rev-insured" label="شمول بیمه">
              <Select
                id="rev-insured"
                value={v.reverseForm.is_insured ? "yes" : "no"}
                onValueChange={(val) => v.setReverseForm({ ...v.reverseForm, is_insured: val === "yes" })}
                options={[
                  { value: "yes", label: "بله (۷٪ کارمند / ۲۳٪ کارفرما)" },
                  { value: "no", label: "خیر" },
                ]}
              />
            </Field>
            <Field id="rev-taxable" label="شمول مالیات">
              <Select
                id="rev-taxable"
                value={v.reverseForm.is_taxable ? "yes" : "no"}
                onValueChange={(val) => v.setReverseForm({ ...v.reverseForm, is_taxable: val === "yes" })}
                options={[
                  { value: "yes", label: "بله (پلکانی ماده ۸۴)" },
                  { value: "no", label: "خیر" },
                ]}
              />
            </Field>
          </div>

          {v.command.error && <ErrorState message={v.command.error.message} />}

          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => v.setReverseOpen(false)}>
              بستن
            </Button>
            <Button type="submit" variant="primary" busy={v.command.busy}>
              <CalculatorIcon size={16} aria-hidden />
              محاسبه اقلام حقوق
            </Button>
          </div>

          {v.reverseResult && (
            <div className="space-y-3 border-t border-border pt-4">
              {v.reverseResult.below_statutory_minimum && (
                <div className="rounded-lg bg-warning-soft border border-warning/30 p-2.5 text-xs text-warning">
                  مبلغ هدف کمتر از جمع حداقل دستمزد و مزایای مصوب است؛ حقوق پایه متناسب کاهش داده شد.
                </div>
              )}

              <div className="grid grid-cols-2 gap-3 rounded-panel bg-canvas p-3 text-xs sm:grid-cols-3">
                <div>
                  <span className="text-muted">حقوق پایه ماهانه:</span>{" "}
                  <span className="font-semibold text-foreground">{amount(v.reverseResult.contract_items.base_salary, v.workspace.unit)}</span>
                </div>
                <div>
                  <span className="text-muted">حق مسکن:</span>{" "}
                  <span className="font-semibold text-foreground">{amount(v.reverseResult.contract_items.housing_allowance, v.workspace.unit)}</span>
                </div>
                <div>
                  <span className="text-muted">بن کارگری:</span>{" "}
                  <span className="font-semibold text-foreground">{amount(v.reverseResult.contract_items.grocery_allowance, v.workspace.unit)}</span>
                </div>
                <div>
                  <span className="text-muted">حق تأهل:</span>{" "}
                  <span className="font-semibold text-foreground">{amount(v.reverseResult.contract_items.marital_allowance, v.workspace.unit)}</span>
                </div>
                <div>
                  <span className="text-muted">حق اولاد:</span>{" "}
                  <span className="font-semibold text-foreground">{amount(v.reverseResult.contract_items.child_allowance, v.workspace.unit)}</span>
                </div>
                <div>
                  <span className="text-muted">حق جذب / مزایای مستمر:</span>{" "}
                  <span className="font-semibold text-primary">{amount(v.reverseResult.contract_items.custom_fixed_allowances, v.workspace.unit)}</span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 rounded-panel border border-border p-3 text-xs sm:grid-cols-4">
                <div>
                  <span className="text-muted">ناخالص فیش:</span>{" "}
                  <div className="font-semibold text-foreground mt-0.5">{amount(v.reverseResult.slip.gross_pay, v.workspace.unit)}</div>
                </div>
                <div>
                  <span className="text-muted">بیمه کارمند (۷٪):</span>{" "}
                  <div className="font-semibold text-analytical mt-0.5">{amount(v.reverseResult.slip.employee_insurance, v.workspace.unit)}</div>
                </div>
                <div>
                  <span className="text-muted">مالیات حقوق:</span>{" "}
                  <div className="font-semibold text-warning mt-0.5">{amount(v.reverseResult.slip.payroll_tax, v.workspace.unit)}</div>
                </div>
                <div>
                  <span className="text-muted">بیمه کارفرما (۲۳٪):</span>{" "}
                  <div className="font-semibold text-analytical mt-0.5">{amount(v.reverseResult.slip.employer_insurance, v.workspace.unit)}</div>
                </div>
              </div>

              <div className="flex items-center justify-between rounded-panel bg-primary-soft p-3.5 border border-primary/20">
                <div className="text-xs font-semibold text-primary">خالص دریافتی محاسبه‌شده:</div>
                <div className="text-lg font-bold text-primary">
                  {amount(v.reverseResult.slip.net_pay, v.workspace.unit)}
                </div>
              </div>
            </div>
          )}
        </form>
      </Drawer>
    </>
  );
}
