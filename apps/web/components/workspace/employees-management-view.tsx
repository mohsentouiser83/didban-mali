"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { ArrowRightIcon, UsersThreeIcon, PlusIcon, PencilSimpleIcon, TrashIcon, ShieldCheckIcon, CheckCircleIcon, CalculatorIcon } from "@phosphor-icons/react";
import { EmployeeSettlementDrawer } from "./employee-settlement-drawer";
import { useEmployees } from "@/hooks/use-employees";
import { useTableSelection } from "@/hooks/use-table-selection";
import { api } from "@/lib/api";
import { runBatchRowAction } from "@/lib/table-batch";
import { persian } from "@/lib/utils";
import { ButtonLink } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/content-states";
import {
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableRowHeader,
  TableCell,
  TableEmptyCell,
  TableSelectAllHead,
  TableSelectCell,
} from "@/components/ui/table";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import { WizardActions, WizardStepPanel, WizardStepper } from "@/components/ui/wizard";
import { NoCompany, PageHeader, Panel } from "./page-parts";

const employeeWizardSteps = [
  { id: "identity", label: "مشخصات هویتی و سازمانی" },
  { id: "banking", label: "اطلاعات بانکی و معافیت‌ها" },
] as const;

export function EmployeeCreateView() {
  const v = useEmployees();
  if (!v.workspace.company) return <NoCompany />;
  return <EmployeeCreateWorkspace key={v.workspace.company.id} />;
}

function EmployeeCreateWorkspace() {
  const router = useRouter();
  const v = useEmployees({
    onSaved: () => router.replace("/payroll/employees"),
  });

  return (
    <>
      <PageHeader
        title="ثبت کارمند جدید"
        icon={UsersThreeIcon}
        action={
          <ButtonLink href="/payroll/employees" variant="secondary">
            <ArrowRightIcon size={18} aria-hidden />
            فهرست کارمندان
          </ButtonLink>
        }
      />
      <Panel>
        {v.loading ? (
          <LoadingState label="در حال آماده‌سازی فرم کارمند..." />
        ) : v.error ? (
          <ErrorState message={v.error.message} />
        ) : !v.canPrepare ? (
          <EmptyState title="دسترسی ثبت کارمند را ندارید." />
        ) : (
          <EmployeeFormWizard v={v} />
        )}
      </Panel>
    </>
  );
}

export function EmployeesManagementView() {
  const v = useEmployees();
  const [settling, setSettling] = useState<{ id: string; full_name?: string } | null>(null);
  const selection = useTableSelection(v.employees, {
    getRowId: (emp) => emp.id,
    isSelectable: () => v.canPrepare,
  });
  if (!v.workspace.company) return <NoCompany />;

  return (
    <>
      <PageHeader
        title="کارمندان"
        icon={UsersThreeIcon}
        action={v.canPrepare && (
          <ButtonLink href="/payroll/employees/new">
            <PlusIcon size={18} aria-hidden />
            افزودن کارمند جدید
          </ButtonLink>
        )}
      />

      {v.loading ? (
        <LoadingState label="در حال دریافت کارمندان..." />
      ) : v.error ? (
        <ErrorState message={v.error.message} />
      ) : (
        <div className="space-y-5">
          <Panel title="فهرست پرسنل">
            <Table
              title="فهرست کارمندان"
              templateFreeImport={v.canPrepare ? { targetFamily: "employees", entryPoint: "payroll_employees" } : undefined}
              batchSelection={
                v.canPrepare
                  ? {
                      selectedCount: selection.selectedCount,
                      selectedRows: selection.selectedRows,
                      onClear: selection.clear,
                      actions: [
                        {
                          id: "delete",
                          label: "حذف انتخاب‌شده‌ها",
                          kind: "delete",
                          danger: true,
                          confirm: {
                            title: (selected) => `حذف یا غیرفعال‌سازی ${persian(selected.length)} کارمند`,
                            description: "کارمندان انتخاب‌شده حذف یا غیرفعال می‌شوند.",
                            confirmLabel: "حذف",
                          },
                          onAction: async (selected) => {
                            const companyId = v.workspace.company?.id;
                            if (!companyId) return;
                            const { succeededIds } = await runBatchRowAction(
                              selected,
                              (emp) =>
                                api(`/companies/${companyId}/employees/${emp.id}`, {
                                  method: "DELETE",
                                  version: emp.version,
                                }),
                              {
                                getId: (emp) => emp.id,
                                itemLabel: "کارمند",
                                verb: "حذف/غیرفعال",
                                onDone: v.refresh,
                              },
                            );
                            selection.removeIds(succeededIds);
                          },
                        },
                      ],
                    }
                  : undefined
              }
            >
              <TableHeader>
                <TableRow>
                  {v.canPrepare && (
                    <TableSelectAllHead
                      checked={selection.headerChecked}
                      onCheckedChange={(checked) => selection.toggleAll(checked)}
                      disabled={selection.selectableRows.length === 0}
                    />
                  )}
                  <TableHead>کد پرسنلی</TableHead>
                  <TableHead>نام و نام خانوادگی</TableHead>
                  <TableHead>عنوان شغلی / واحد</TableHead>
                  <TableHead>وضعیت</TableHead>
                  <TableHead className="text-end">عملیات</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {v.employees.length ? (
                  v.employees.map((emp) => (
                    <TableRow key={emp.id} selected={selection.isSelected(emp)}>
                      {v.canPrepare && (
                        <TableSelectCell
                          checked={selection.isSelected(emp)}
                          onCheckedChange={(checked) => selection.toggleRow(emp, checked)}
                          label={`انتخاب ${emp.full_name}`}
                        />
                      )}
                      <TableRowHeader>
                        <span dir="ltr" className="tabular-nums">{emp.employee_code}</span>
                      </TableRowHeader>
                      <TableCell className="font-medium">{emp.full_name}</TableCell>
                      <TableCell>{emp.job_title || emp.department || "—"}</TableCell>
                      <TableCell>
                        {emp.active ? (
                          <span className="inline-flex items-center gap-1 text-xs text-emerald-600">
                            <CheckCircleIcon size={14} weight="fill" /> فعال
                          </span>
                        ) : (
                          <span className="text-xs text-muted">غیرفعال</span>
                        )}
                      </TableCell>
                      <TableCell className="text-end">
                        <TableRowActions label={`عملیات ${emp.full_name}`}>
                          <TableRowAction
                            onClick={() => v.openEdit(emp)}
                            title="ویرایش"
                            icon={<PencilSimpleIcon size={16} />}
                          >
                            ویرایش
                          </TableRowAction>
                          {v.canPrepare && (
                            <TableRowAction
                              onClick={() => setSettling(emp)}
                              title="تسویه حساب پایان کار"
                              icon={<CalculatorIcon size={16} />}
                            >
                              تسویه حساب پایان کار
                            </TableRowAction>
                          )}
                          <TableRowAction
                            onClick={() => v.requestRemove(emp)}
                            aria-label={`حذف یا غیرفعال‌سازی ${emp.full_name}`}
                            icon={<TrashIcon size={16} />}
                            danger
                          >
                            حذف
                          </TableRowAction>
                        </TableRowActions>
                      </TableCell>
                    </TableRow>
                  ))
                ) : (
                  <TableEmptyCell
                    colSpan={v.canPrepare ? 6 : 5}
                    title="کارمندی یافت نشد"
                  />
                )}
              </TableBody>
            </Table>
          </Panel>
        </div>
      )}

      {/* Edit Employee Drawer */}
      <EmployeeSettlementDrawer
        key={settling?.id ?? "closed"}
        employee={settling}
        onClose={() => setSettling(null)}
      />

      <Drawer
        open={v.canPrepare && v.formOpen}
        onOpenChange={(open) => !open && v.closeForm()}
        title={v.editing ? "ویرایش مشخصات کارمند" : "ثبت کارمند جدید"}
        className="max-w-2xl"
      >
        {v.formOpen && <EmployeeFormWizard v={v} />}
      </Drawer>
      <ConfirmDialog
        open={v.canPrepare && !!v.deleting}
        onOpenChange={(open) => { if (!open) v.cancelRemove(); }}
        title="حذف یا غیرفعال‌سازی کارمند"
        busy={v.command.busy}
        onConfirm={v.remove}
      >
        <p>«{v.deleting?.full_name}» حذف می‌شود.</p>
        <FormMessage error>{v.command.error?.message}</FormMessage>
      </ConfirmDialog>
    </>
  );
}

function EmployeeFormWizard({ v }: { v: ReturnType<typeof useEmployees> }) {
  const [step, setStep] = useState<(typeof employeeWizardSteps)[number]["id"]>("identity");
  const stepHeadingRef = useRef<HTMLHeadingElement>(null);
  const isIdentityStep = step === "identity";
  const step1Valid = Boolean(v.form.first_name.trim() && v.form.last_name.trim());

  function goToStep(next: (typeof employeeWizardSteps)[number]["id"]) {
    setStep(next);
    requestAnimationFrame(() => stepHeadingRef.current?.focus());
  }

  return (
    <div className="space-y-5">
      <WizardStepper
        steps={employeeWizardSteps}
        currentStep={step}
        ariaLabel="مراحل ثبت کارمند"
      />
      <Form
        aria-labelledby="employee-wizard-step"
        onSubmit={(event) => {
          event.preventDefault();
          if (isIdentityStep) {
            if (step1Valid) goToStep("banking");
            return;
          }
          void v.save();
        }}
      >
        <WizardStepPanel
          stepKey={step}
          heading={isIdentityStep ? employeeWizardSteps[0].label : employeeWizardSteps[1].label}
          headingId="employee-wizard-step"
          headingRef={stepHeadingRef}
        >
          {isIdentityStep ? (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field id="emp-first-name" label="نام" required>
                <Input
                  id="emp-first-name"
                  required
                  value={v.form.first_name}
                  onChange={(e) => v.setForm({ ...v.form, first_name: e.target.value })}
                  placeholder="نام"
                />
              </Field>
              <Field id="emp-last-name" label="نام خانوادگی" required>
                <Input
                  id="emp-last-name"
                  required
                  value={v.form.last_name}
                  onChange={(e) => v.setForm({ ...v.form, last_name: e.target.value })}
                  placeholder="نام خانوادگی"
                />
              </Field>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Field id="emp-identity-type" label="نوع هویت">
                <Select
                  value={v.form.identity_type || "national_id"}
                  onValueChange={(val) => v.setForm({ ...v.form, identity_type: val as "national_id" | "foreign_national_id" })}
                  options={[
                    { value: "national_id", label: "کد ملی (ایرانی)" },
                    { value: "foreign_national_id", label: "کد فراگیر اتباع (غیر ایرانی)" },
                  ]}
                />
              </Field>
              <Field id="emp-national-id" label="کد ملی / شناسه فراگیر">
                <Input
                  value={v.form.national_id || ""}
                  onChange={(e) => v.setForm({ ...v.form, national_id: e.target.value })}
                  placeholder="۱۰ رقم یا شناسه اتباع"
                />
              </Field>
              <Field id="emp-insurance" label="شماره بیمه تأمین اجتماعی">
                <Input
                  value={v.form.insurance_number || ""}
                  onChange={(e) => v.setForm({ ...v.form, insurance_number: e.target.value })}
                  placeholder="شماره بیمه"
                />
              </Field>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Field id="emp-marital" label="وضعیت تأهل">
                <Select
                  value={v.form.marital_status || "single"}
                  onValueChange={(val) => v.setForm({ ...v.form, marital_status: val as "single" | "married" })}
                  options={[
                    { value: "single", label: "مجرد" },
                    { value: "married", label: "متأهل (مشمول حق تأهل)" },
                  ]}
                />
              </Field>
              <Field id="emp-children" label="تعداد فرزندان مشمول حق اولاد">
                <Input
                  type="number"
                  min="0"
                  max="20"
                  value={String(v.form.children_count || 0)}
                  onChange={(e) => v.setForm({ ...v.form, children_count: Number(e.target.value) || 0 })}
                />
              </Field>
              <Field id="emp-job" label="عنوان شغل / سمت">
                <Input
                  value={v.form.job_title || ""}
                  onChange={(e) => v.setForm({ ...v.form, job_title: e.target.value })}
                />
              </Field>
            </div>
          </div>
          ) : (
          <div className="space-y-5">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Field id="emp-iban" label="شماره شبا">
                <Input
                  dir="ltr"
                  value={v.form.iban || ""}
                  onChange={(e) => v.setForm({ ...v.form, iban: e.target.value })}
                  placeholder="IR..."
                />
              </Field>
              <Field id="emp-bank" label="نام بانک">
                <Input
                  value={v.form.bank_name || ""}
                  onChange={(e) => v.setForm({ ...v.form, bank_name: e.target.value })}
                />
              </Field>
              <Field id="emp-account" label="شماره حساب">
                <Input
                  dir="ltr"
                  value={v.form.account_number || ""}
                  onChange={(e) => v.setForm({ ...v.form, account_number: e.target.value })}
                  placeholder="شماره حساب"
                />
              </Field>
            </div>

            <div className="space-y-3 rounded-panel border border-border p-4 bg-canvas/50">
              <div className="flex items-center gap-2 text-primary font-medium text-sm">
                <ShieldCheckIcon size={18} />
                <span>شرایط خاص و معافیت‌های قانونی (شورای عالی کار و مالیات)</span>
              </div>

              <div className="space-y-3 pt-1">
                <div>
                  <Checkbox
                    checked={v.form.is_veteran_or_child || false}
                    onCheckedChange={(checked) => v.setForm({ ...v.form, is_veteran_or_child: !!checked })}
                    label="ایثارگر، جانباز یا فرزند شاهد و جانباز (ماده ۵۶ قانون جامع ایثارگران)"
                  />
                </div>

                <div>
                  <Checkbox
                    checked={v.form.is_foreign_national || false}
                    onCheckedChange={(checked) => v.setForm({ ...v.form, is_foreign_national: !!checked })}
                    label="تبعه خارجی دارای پروانه کار (حذف ۳٪ بیمه بیکاری)"
                  />
                </div>

                <div>
                  <Checkbox
                    checked={v.form.is_science_park_staff || false}
                    onCheckedChange={(checked) => v.setForm({ ...v.form, is_science_park_staff: !!checked })}
                    label="شاغل در شرکت دانش‌بنیان / پارک علم و فناوری (بند چ ماده ۸ قانون جهش تولید)"
                  />
                </div>

                <div>
                  <Checkbox
                    checked={v.form.has_disability_charge || false}
                    onCheckedChange={(checked) => v.setForm({ ...v.form, has_disability_charge: !!checked })}
                    label="سرپرست / ولیّ فرد دارای معلولیت شدید (ماده ۲۵ قانون حمایت از حقوق معلولان)"
                  />
                </div>

                <div>
                  <Checkbox
                    checked={v.form.is_underdeveloped_region || false}
                    onCheckedChange={(checked) => v.setForm({ ...v.form, is_underdeveloped_region: !!checked })}
                    label="شاغل در مناطق محروم و کمتر توسعه‌یافته (ماده ۹۲ ق.م.م)"
                  />
                </div>

                <div>
                  <Checkbox
                    checked={v.form.is_retired || false}
                    onCheckedChange={(checked) => v.setForm({ ...v.form, is_retired: !!checked })}
                    label="بازنشسته شاغل"
                  />
                </div>
              </div>
            </div>
            <FormMessage error>{v.command.error?.message}</FormMessage>
          </div>
          )}
        </WizardStepPanel>
        <WizardActions
          isFirstStep={isIdentityStep}
          isLastStep={!isIdentityStep}
          onPrev={() => goToStep("identity")}
          submitLabel={v.editing ? "ذخیره تغییرات" : "ثبت کارمند"}
          busy={v.command.busy}
          nextDisabled={!step1Valid}
        />
      </Form>
    </div>
  );
}
