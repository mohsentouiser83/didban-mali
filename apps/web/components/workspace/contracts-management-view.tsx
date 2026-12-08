"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { ArrowRightIcon, BooksIcon, PlusIcon, PencilSimpleIcon, CheckCircleIcon } from "@phosphor-icons/react";
import { useContracts } from "@/hooks/use-contracts";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { ButtonLink } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/content-states";
import { Table, TableHeader, TableBody, TableHead, TableRow, TableRowHeader, TableCell, TableEmptyCell } from "@/components/ui/table";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import { WizardActions, WizardStepPanel, WizardStepper } from "@/components/ui/wizard";
import { NoCompany, PageHeader, Panel } from "./page-parts";
import type { EmployeeContract } from "@/lib/api";
import { amount, displayDate } from "@/lib/utils";

const contractWizardSteps = [
  { id: "details", label: "مشخصات و طرف قرارداد" },
  { id: "compensation", label: "حقوق، مزایا و شمولیت" },
] as const;

export function ContractCreateView() {
  const v = useContracts();
  if (!v.workspace.company) return <NoCompany />;
  return <ContractCreateWorkspace key={v.workspace.company.id} />;
}

function ContractCreateWorkspace() {
  const router = useRouter();
  const v = useContracts({
    onSaved: () => router.replace("/payroll/contracts"),
  });

  return (
    <>
      <PageHeader
        title="ثبت قرارداد جدید"
        icon={BooksIcon}
        action={
          <ButtonLink href="/payroll/contracts" variant="secondary">
            <ArrowRightIcon size={18} aria-hidden />
            فهرست قراردادها
          </ButtonLink>
        }
      />
      <Panel>
        {v.loading ? (
          <LoadingState label="در حال آماده‌سازی فرم قرارداد..." />
        ) : v.error ? (
          <ErrorState message={v.error.message} />
        ) : !v.canPrepare ? (
          <EmptyState title="دسترسی ثبت قرارداد را ندارید." />
        ) : (
          <ContractFormWizard v={v} />
        )}
      </Panel>
    </>
  );
}

const contractTypeLabels: Record<string, string> = {
  full_time: "تمام‌وقت (قانون کار)",
  part_time: "پاره‌وقت (ماده ۳۹)",
  hourly: "ساعتی",
  project: "پروژه‌ای / مشاوره‌ای",
  honorarium: "حق‌الزحمه‌ای (مشاوره‌ای / ماده ۳۸ و تبصره ۱ ماده ۸۶)",
};

export function ContractsManagementView() {
  const v = useContracts();
  if (!v.workspace.company) return <NoCompany />;

  return (
    <>
      <PageHeader
        title="قرارداد کارمندان"
        icon={BooksIcon}
        action={v.canPrepare && (
          <ButtonLink href="/payroll/contracts/new">
            <PlusIcon size={18} aria-hidden />
            ثبت قرارداد جدید
          </ButtonLink>
        )}
      />

      {v.loading ? (
        <LoadingState label="در حال بارگذاری قراردادها..." />
      ) : v.error ? (
        <ErrorState message={v.error.message} />
      ) : (
        <div className="space-y-5">
          <Panel title="فهرست قراردادهای کارمندان">
            <Table title="قراردادهای کارمندان" importTarget="contracts" onImport={v.canPrepare ? v.importFromExcel : undefined}>
              <TableHeader>
                <TableRow>
                  <TableHead>شماره قرارداد</TableHead>
                  <TableHead>کارمند</TableHead>
                  <TableHead>نوع قرارداد</TableHead>
                  <TableHead>تاریخ شروع</TableHead>
                  <TableHead>تاریخ پایان</TableHead>
                  <TableHead>حقوق پایه ({v.workspace.unit === "IRR" ? "ریال" : "تومان"})</TableHead>
                  <TableHead>بن و مسکن</TableHead>
                  <TableHead>وضعیت</TableHead>
                  <TableHead>قرارداد مبنای الحاقیه</TableHead>
                  <TableHead className="text-end">عملیات</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {v.contracts.length ? (
                  v.contracts.map((con) => (
                    <TableRow key={con.id}>
                      <TableRowHeader>
                        <span dir="ltr" className="font-mono">{con.contract_number}</span>
                      </TableRowHeader>
                      <TableCell className="font-medium">
                        {con.employee_name} <span className="text-xs text-muted">({con.employee_code})</span>
                      </TableCell>
                      <TableCell>{contractTypeLabels[con.contract_type] || con.contract_type}</TableCell>
                      <TableCell>{displayDate(con.start_date)}</TableCell>
                      <TableCell>{con.end_date ? displayDate(con.end_date) : "نامحدود"}</TableCell>
                      <TableCell className="font-medium">
                        {amount(con.base_salary, v.workspace.unit)}
                      </TableCell>
                      <TableCell>
                        {amount(
                          String(BigInt(con.housing_allowance || 0) + BigInt(con.grocery_allowance || 0)),
                          v.workspace.unit,
                        )}
                      </TableCell>
                      <TableCell>
                        {con.status === "active" ? (
                          <span className="inline-flex items-center gap-1 text-xs text-emerald-600">
                            <CheckCircleIcon size={14} weight="fill" /> فعال
                          </span>
                        ) : con.status === "terminated" ? (
                          <span className="text-xs text-rose-600">خاتمه‌یافته</span>
                        ) : (
                          <span className="text-xs text-amber-600">پیش‌نویس</span>
                        )}
                      </TableCell>
                      <TableCell>
                        {con.amendment_of_contract_id
                          ? v.contractNumbers.get(con.amendment_of_contract_id) ?? "—"
                          : "—"}
                      </TableCell>
                      <TableCell className="text-end">
                        <TableRowActions label={`عملیات ${con.contract_number}`}>
                          <TableRowAction
                            onClick={() => v.openEdit(con)}
                            title="ویرایش"
                            icon={<PencilSimpleIcon size={16} />}
                          >
                            ویرایش
                          </TableRowAction>
                        </TableRowActions>
                      </TableCell>
                    </TableRow>
                  ))
                ) : (
                  <TableEmptyCell
                    colSpan={10}
                    title="قراردادی ثبت نشده است"
                    action={
                      v.canPrepare ? (
                        <ButtonLink href="/payroll/contracts/new" variant="secondary">
                          ثبت اولین قرارداد
                        </ButtonLink>
                      ) : undefined
                    }
                  />
                )}
              </TableBody>
            </Table>
          </Panel>
        </div>
      )}

      {/* Edit Contract Drawer */}
      <Drawer
        open={v.canPrepare && v.formOpen}
        onOpenChange={(open) => !open && v.closeForm()}
        title={v.editing ? "ویرایش قرارداد" : "ثبت قرارداد جدید"}
        className="max-w-2xl"
      >
        {v.formOpen && <ContractFormWizard v={v} />}
      </Drawer>
    </>
  );
}

function ContractFormWizard({ v }: { v: ReturnType<typeof useContracts> }) {
  const [step, setStep] = useState<(typeof contractWizardSteps)[number]["id"]>("details");
  const stepHeadingRef = useRef<HTMLHeadingElement>(null);
  const isDetailsStep = step === "details";
  const step1Valid = Boolean(v.form.employee_id && v.form.start_date);

  function goToStep(next: (typeof contractWizardSteps)[number]["id"]) {
    setStep(next);
    requestAnimationFrame(() => stepHeadingRef.current?.focus());
  }

  return (
    <div className="space-y-5">
      <WizardStepper
        steps={contractWizardSteps}
        currentStep={step}
        ariaLabel="مراحل ثبت قرارداد"
      />
      <Form
        aria-labelledby="contract-wizard-step"
        onSubmit={(event) => {
          event.preventDefault();
          if (isDetailsStep) {
            if (step1Valid) goToStep("compensation");
            return;
          }
          void v.save();
        }}
      >
        <WizardStepPanel
          stepKey={step}
          heading={isDetailsStep ? contractWizardSteps[0].label : contractWizardSteps[1].label}
          headingId="contract-wizard-step"
          headingRef={stepHeadingRef}
        >
          {isDetailsStep ? (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field id="con-emp" label="کارمند" required>
                <Select
                  value={v.form.employee_id}
                  onValueChange={(employee_id) => v.setForm({ ...v.form, employee_id, amendment_of_contract_id: null })}
                  options={v.employees.map((e) => ({
                    value: e.id,
                    label: `${e.full_name} (${e.employee_code})`,
                  }))}
                  disabled={!!v.editing}
                  {...ENTITY_CREATE_PROPS.employee}
                />
              </Field>
              <Field id="con-workshop" label="کارگاه">
                <Select id="con-workshop" value={v.form.workshop_id ?? "none"}
                  options={[{ value: "none", label: "بدون کارگاه" }, ...v.workshopOptions]}
                  onValueChange={(value) => v.setForm({ ...v.form, workshop_id: value === "none" ? null : value })}
                  searchable />
              </Field>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Field id="con-type" label="نوع قرارداد" required>
                <Select
                  value={v.form.contract_type || "full_time"}
                  onValueChange={(val) => v.setForm({ ...v.form, contract_type: val as EmployeeContract["contract_type"] })}
                  options={[
                    { value: "full_time", label: "تمام‌وقت (مبنای قانون کار)" },
                    { value: "part_time", label: "پاره‌وقت (ماده ۳۹ نسبت به ساعت)" },
                    { value: "hourly", label: "ساعتی" },
                    { value: "project", label: "پروژه‌ای / مشاوره‌ای" },
                    { value: "honorarium", label: "حق‌الزحمه‌ای (مشاوره‌ای / ماده ۳۸ و تبصره ۱ ماده ۸۶)" },
                  ]}
                />
              </Field>
              <Field id="con-start" label="تاریخ شروع قرارداد" required>
                <PersianDatePicker
                  id="con-start"
                  value={String(v.form.start_date || "")}
                  onChange={(val) => v.setForm({ ...v.form, start_date: val })}
                  label="تاریخ شروع قرارداد"
                />
              </Field>
              <Field id="con-end" label="تاریخ پایان قرارداد">
                <PersianDatePicker
                  id="con-end"
                  value={String(v.form.end_date || "")}
                  onChange={(val) => v.setForm({ ...v.form, end_date: val || null })}
                  label="تاریخ پایان قرارداد"
                />
              </Field>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <Field id="con-location" label="محل کار">
                <Input id="con-location" maxLength={200} value={v.form.work_location ?? ""}
                  onChange={(event) => v.setForm({ ...v.form, work_location: event.target.value })} />
              </Field>
              <Field id="con-description" label="شرح کار">
                <Input id="con-description" maxLength={300} value={v.form.work_description ?? ""}
                  onChange={(event) => v.setForm({ ...v.form, work_description: event.target.value })} />
              </Field>
              <Field id="con-hours" label="ساعت کار هفتگی">
                <Input id="con-hours" inputMode="decimal" maxLength={20} value={String(v.form.weekly_hours ?? "")}
                  onChange={(event) => v.setForm({ ...v.form, weekly_hours: event.target.value })} />
              </Field>
              <Field id="con-status" label="وضعیت" required>
                <Select id="con-status" value={v.form.status ?? "active"}
                  options={[{ value: "active", label: "فعال" }, { value: "draft", label: "پیش‌نویس" },
                    { value: "terminated", label: "پایان‌یافته" }]}
                  onValueChange={(status) => v.setForm({ ...v.form, status: status as EmployeeContract["status"] })} />
              </Field>
              <Field id="con-conclusion" label="تاریخ انعقاد">
                <PersianDatePicker id="con-conclusion" label="تاریخ انعقاد" value={v.form.conclusion_date ?? ""}
                  onChange={(value) => v.setForm({ ...v.form, conclusion_date: value || null })} />
              </Field>
              <Field id="con-amendment" label="قرارداد مبنای الحاقیه">
                <Select id="con-amendment" value={v.form.amendment_of_contract_id ?? "none"}
                  options={[{ value: "none", label: "بدون الحاقیه" }, ...v.amendmentOptions]}
                  onValueChange={(value) => v.setForm({ ...v.form, amendment_of_contract_id: value === "none" ? null : value })}
                  searchable />
              </Field>
            </div>
          </div>
          ) : (
          <div className="space-y-5">
            <div className="space-y-4">
              <h4 className="text-xs font-semibold text-muted">اقلام حقوق پایه و مزایای قانونی (به ریال)</h4>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Field id="con-base" label="حقوق پایه ماهانه" required>
                  <AmountInput
                    value={String(v.form.base_salary || "0")}
                    onValueChange={(val: string) => v.setForm({ ...v.form, base_salary: val })}
                  />
                </Field>
                <Field id="con-daily" label="دستمزد روزانه یا ساعتی">
                  <AmountInput
                    value={String(v.form.daily_rate || "0")}
                    onValueChange={(val: string) => v.setForm({ ...v.form, daily_rate: val })}
                  />
                </Field>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Field id="con-housing" label="کمک‌هزینه مسکن">
                  <AmountInput
                    value={String(v.form.housing_allowance || "9000000")}
                    onValueChange={(val: string) => v.setForm({ ...v.form, housing_allowance: val })}
                  />
                </Field>
                <Field id="con-grocery" label="بن خواروبار (اقلام مصرفی)">
                  <AmountInput
                    value={String(v.form.grocery_allowance || "14000000")}
                    onValueChange={(val: string) => v.setForm({ ...v.form, grocery_allowance: val })}
                  />
                </Field>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <Field id="con-marital" label="حق تأهل ماهانه">
                  <AmountInput
                    value={String(v.form.marital_allowance || "0")}
                    onValueChange={(val: string) => v.setForm({ ...v.form, marital_allowance: val })}
                  />
                </Field>
                <Field id="con-child" label="حق اولاد توافقی (خالی = مصوب قانونی)">
                  <AmountInput
                    value={String(v.form.child_allowance || "0")}
                    onValueChange={(val: string) => v.setForm({ ...v.form, child_allowance: val })}
                  />
                </Field>
                <Field id="con-tenure" label="پایه سنوات ماهانه">
                  <AmountInput
                    value={String(v.form.tenure_allowance || "0")}
                    onValueChange={(val: string) => v.setForm({ ...v.form, tenure_allowance: val })}
                  />
                </Field>
              </div>
            </div>

            <div className="space-y-3 rounded-panel border border-border p-4 bg-canvas/50">
              <h4 className="text-xs font-semibold text-muted">قواعد شمولیت</h4>
              <div className="flex flex-wrap gap-6 pt-1">
                <div className="space-y-1">
                  <Checkbox
                    checked={v.form.is_insured ?? true}
                    onCheckedChange={(checked) => v.setForm({ ...v.form, is_insured: !!checked })}
                    label="مشمول بیمه تأمین اجتماعی"
                  />
                </div>
                <div className="space-y-1">
                  <Checkbox
                    checked={v.form.is_taxable ?? true}
                    onCheckedChange={(checked) => v.setForm({ ...v.form, is_taxable: !!checked })}
                    label="مشمول مالیات بر درآمد حقوق"
                  />
                </div>
              </div>
            </div>
            <FormMessage error>{v.command.error?.message}</FormMessage>
          </div>
          )}
        </WizardStepPanel>
        <WizardActions
          isFirstStep={isDetailsStep}
          isLastStep={!isDetailsStep}
          onPrev={() => goToStep("details")}
          submitLabel={v.editing ? "ذخیره تغییرات" : "ثبت قرارداد"}
          busy={v.command.busy}
          nextDisabled={!step1Valid}
        />
      </Form>
    </div>
  );
}
