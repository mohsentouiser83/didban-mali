"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input, Textarea } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { WizardActions, WizardStepPanel, WizardStepper } from "@/components/ui/wizard";
import {
  counterpartyEntityKindOptions,
  counterpartyForm,
  counterpartyFormKind,
  counterpartyNationalIdLabel,
  counterpartyTypeOptions,
  isValidIranianNationalId,
  normalizeDigits,
  type Counterparty,
  type CounterpartyEntityKind,
  type CounterpartyForm,
  type CounterpartyType,
  type PersonnelDetails,
} from "@/lib/commercial";

const wizardSteps = [
  { id: "identity", label: "اطلاعات هویتی و تجاری" },
  { id: "personnel", label: "اطلاعات پرسنلی و حقوقی" },
] as const;

export function CounterpartyFormBody({
  row,
  readOnly,
  busy,
  error,
  onSave,
}: {
  row?: Counterparty;
  readOnly: boolean;
  busy: boolean;
  error?: string;
  onSave: (form: CounterpartyForm) => void;
}) {
  const [form, setForm] = useState(() => counterpartyForm(row));
  const [step, setStep] = useState<(typeof wizardSteps)[number]["id"]>("identity");
  const [clientError, setClientError] = useState("");
  const isNaturalPerson = form.entity_kind === "natural_person";
  const isLegalEntity = form.entity_kind === "legal_entity";
  const isPartnership = form.entity_kind === "partnership";
  const isEmployee = form.roles.includes("employee");
  const originalKind = counterpartyFormKind(row);
  const economicCodeRequired =
    isPartnership && (originalKind !== form.entity_kind || Boolean(row?.economic_code));
  const showRegistrationNumber = !isNaturalPerson || Boolean(form.registration_number.trim());

  function update<K extends keyof CounterpartyForm>(key: K, value: CounterpartyForm[K]) {
    setForm((previous) => ({ ...previous, [key]: value }));
    setClientError("");
  }

  function updatePersonnel<K extends keyof PersonnelDetails>(
    key: K,
    value: PersonnelDetails[K],
  ) {
    setForm((previous) => ({
      ...previous,
      personnel: { ...previous.personnel, [key]: value },
    }));
    setClientError("");
  }

  function toggleRole(role: CounterpartyType, checked: boolean) {
    setForm((prev) => {
      const nextRoles = checked
        ? Array.from(new Set([...prev.roles, role]))
        : prev.roles.filter((r) => r !== role);
      const nextType =
        nextRoles.length === 1 ? nextRoles[0] : nextRoles.length > 1 ? "other" : "";
      return { ...prev, roles: nextRoles, type: nextType };
    });
    setClientError("");
  }

  function validateStep1(): boolean {
    if (!form.name.trim()) {
      setClientError("نام طرف‌حساب را وارد کنید.");
      return false;
    }
    if (!form.roles.length) {
      setClientError("حداقل یک نقش تجاری انتخاب کنید.");
      return false;
    }
    const national = normalizeDigits(form.national_id).trim();
    if (!isPartnership && national && isNaturalPerson && !isValidIranianNationalId(national)) {
      setClientError("کد ملی واردشده معتبر نیست (باید ۱۰ رقم و دارای رقم کنترل صحیح باشد).");
      return false;
    }
    if (economicCodeRequired && !form.economic_code.trim()) {
      setClientError("شناسه اقتصادی مشارکت را وارد کنید.");
      return false;
    }
    setClientError("");
    return true;
  }

  const isFirstStep = step === "identity";
  const canProceed = Boolean(form.name.trim() && form.roles.length);

  return (
    <Form
      onSubmit={(event) => {
        event.preventDefault();
        if (readOnly) return;
        if (isFirstStep) {
          if (!validateStep1()) return;
          if (isEmployee) {
            setStep("personnel");
            return;
          }
          onSave(form);
          return;
        }
        if (!validateStep1()) {
          setStep("identity");
          return;
        }
        onSave(form);
      }}
    >
      {row && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-border/70 bg-canvas/50 px-3.5 py-2.5 text-sm">
          <span className="text-muted">کد طرف‌حساب</span>
          <Badge tone="neutral">
            <bdi>{row.code}</bdi>
          </Badge>
        </div>
      )}

      <WizardStepper
        steps={[...wizardSteps]}
        currentStep={step}
      />

      <WizardStepPanel stepKey={step}>
        {step === "identity" ? (
          <div className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field id="party-name" label={isLegalEntity ? "نام شرکت" : "نام"} required>
                <Input
                  id="party-name"
                  value={form.name}
                  maxLength={200}
                  required
                  readOnly={readOnly}
                  onChange={(event) => update("name", event.target.value)}
                />
              </Field>
              <Field id="party-entity-kind" label="نوع شخصیت" required>
                <Select
                  id="party-entity-kind"
                  value={form.entity_kind}
                  options={[...counterpartyEntityKindOptions]}
                  disabled={readOnly || busy}
                  onValueChange={(value) =>
                    setForm((previous) => ({
                      ...previous,
                      entity_kind: value as CounterpartyEntityKind,
                      national_id:
                        value === originalKind ? row?.national_id ?? "" : "",
                    }))
                  }
                />
              </Field>
              <Field id="party-credit" label="سقف اعتبار (ریال)">
                <AmountInput
                  id="party-credit"
                  value={form.credit_limit_irr}
                  maxLength={80}
                  readOnly={readOnly}
                  onValueChange={(value) => update("credit_limit_irr", value)}
                />
              </Field>
              {!isPartnership && (
                <Field
                  id="party-national_id"
                  label={counterpartyNationalIdLabel(form.entity_kind)}
                >
                  <Input
                    id="party-national_id"
                    value={form.national_id}
                    maxLength={isNaturalPerson ? 10 : 11}
                    inputMode="numeric"
                    dir="ltr"
                    readOnly={readOnly}
                    onChange={(event) => update("national_id", event.target.value)}
                  />
                </Field>
              )}
            </div>

            <Field id="party-roles" label="نقش‌های تجاری" required>
              <div className="flex flex-wrap gap-4 pt-1">
                {counterpartyTypeOptions.map((option) => (
                  <Checkbox
                    key={option.value}
                    id={`party-role-${option.value}`}
                    checked={form.roles.includes(option.value)}
                    disabled={readOnly || busy}
                    onCheckedChange={(checked) =>
                      toggleRole(option.value, Boolean(checked))
                    }
                    label={option.label}
                  />
                ))}
              </div>
            </Field>

            <div className="space-y-3 rounded-control border border-border/70 bg-canvas/40 p-3.5">
              <h3 className="text-sm font-medium text-foreground">
                مشخصات ثبتی و مالیاتی
              </h3>
              <div className="grid gap-4 sm:grid-cols-2">
                {showRegistrationNumber && (
                  <Field id="party-registration_number" label="شماره ثبت">
                    <Input
                      id="party-registration_number"
                      value={form.registration_number}
                      maxLength={40}
                      dir="ltr"
                      readOnly={readOnly}
                      onChange={(event) =>
                        update("registration_number", event.target.value)
                      }
                    />
                  </Field>
                )}
                <Field
                  id="party-economic_code"
                  label={
                    isPartnership
                      ? "شناسه اقتصادی"
                      : isNaturalPerson
                        ? "کد اقتصادی (اختیاری)"
                        : "کد اقتصادی"
                  }
                  required={economicCodeRequired}
                >
                  <Input
                    id="party-economic_code"
                    value={form.economic_code}
                    maxLength={16}
                    inputMode="numeric"
                    required={economicCodeRequired}
                    dir="ltr"
                    readOnly={readOnly}
                    onChange={(event) =>
                      update("economic_code", event.target.value)
                    }
                  />
                </Field>
              </div>
            </div>

            <div className="space-y-3 rounded-control border border-border/70 bg-canvas/40 p-3.5">
              <h3 className="text-sm font-medium text-foreground">
                راه‌های تماس و نشانی
              </h3>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field id="party-phone" label="تلفن">
                  <Input
                    id="party-phone"
                    value={form.phone}
                    maxLength={50}
                    dir="ltr"
                    readOnly={readOnly}
                    onChange={(event) => update("phone", event.target.value)}
                  />
                </Field>
                <Field id="party-email" label="ایمیل">
                  <Input
                    id="party-email"
                    value={form.email}
                    maxLength={150}
                    dir="ltr"
                    readOnly={readOnly}
                    onChange={(event) => update("email", event.target.value)}
                  />
                </Field>
                <Field id="party-postal_code" label="کد پستی">
                  <Input
                    id="party-postal_code"
                    value={form.postal_code}
                    maxLength={20}
                    dir="ltr"
                    readOnly={readOnly}
                    onChange={(event) =>
                      update("postal_code", event.target.value)
                    }
                  />
                </Field>
              </div>
              <Field id="party-address" label="نشانی">
                <Textarea
                  id="party-address"
                  value={form.address}
                  maxLength={500}
                  readOnly={readOnly}
                  onChange={(event) => update("address", event.target.value)}
                />
              </Field>
            </div>

            <div className="flex items-center justify-between gap-3">
              <span>طرف‌حساب فعال</span>
              <Switch
                label="طرف‌حساب فعال"
                checked={form.active}
                disabled={readOnly || busy}
                onCheckedChange={(value) => update("active", value)}
              />
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            {!isEmployee && (
              <div className="rounded-control border border-border/70 bg-canvas/50 p-3 text-sm text-muted">
                نقش «کارمند» انتخاب نشده است؛ در صورت نیاز به ثبت اطلاعات پرسنلی، از مرحلهٔ قبل نقش کارمند را فعال کنید یا مستقیماً ذخیره نمایید.
              </div>
            )}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field id="party-emp-code" label="کد پرسنلی">
                <Input
                  id="party-emp-code"
                  dir="ltr"
                  value={form.personnel.employee_code}
                  readOnly={readOnly || !isEmployee}
                  onChange={(e) => updatePersonnel("employee_code", e.target.value)}
                />
              </Field>
              <Field id="party-emp-insurance" label="شماره بیمه">
                <Input
                  id="party-emp-insurance"
                  dir="ltr"
                  value={form.personnel.insurance_number}
                  readOnly={readOnly || !isEmployee}
                  onChange={(e) => updatePersonnel("insurance_number", e.target.value)}
                />
              </Field>
              <Field id="party-emp-father" label="نام پدر">
                <Input
                  id="party-emp-father"
                  value={form.personnel.father_name}
                  readOnly={readOnly || !isEmployee}
                  onChange={(e) => updatePersonnel("father_name", e.target.value)}
                />
              </Field>
              <Field id="party-emp-hire" label="تاریخ استخدام">
                <PersianDatePicker
                  id="party-emp-hire"
                  value={form.personnel.hire_date}
                  onChange={(d) => updatePersonnel("hire_date", d)}
                />
              </Field>
              <Field id="party-emp-job" label="سمت شغلی">
                <Input
                  id="party-emp-job"
                  value={form.personnel.job_title}
                  readOnly={readOnly || !isEmployee}
                  onChange={(e) => updatePersonnel("job_title", e.target.value)}
                />
              </Field>
              <Field id="party-emp-dept" label="واحد / دپارتمان">
                <Input
                  id="party-emp-dept"
                  value={form.personnel.department}
                  readOnly={readOnly || !isEmployee}
                  onChange={(e) => updatePersonnel("department", e.target.value)}
                />
              </Field>
              <Field id="party-emp-marital" label="وضعیت تأهل">
                <Select
                  id="party-emp-marital"
                  value={form.personnel.marital_status}
                  disabled={readOnly || !isEmployee}
                  options={[
                    { value: "single", label: "مجرد" },
                    { value: "married", label: "متأهل" },
                  ]}
                  onValueChange={(v) =>
                    updatePersonnel("marital_status", v as "single" | "married")
                  }
                />
              </Field>
              <Field id="party-emp-children" label="تعداد فرزندان">
                <Input
                  id="party-emp-children"
                  type="number"
                  min={0}
                  max={20}
                  dir="ltr"
                  value={String(form.personnel.children_count)}
                  readOnly={readOnly || !isEmployee}
                  onChange={(e) =>
                    updatePersonnel("children_count", Number(e.target.value) || 0)
                  }
                />
              </Field>
              <Field id="party-emp-bank" label="نام بانک (حقوق)">
                <Input
                  id="party-emp-bank"
                  value={form.personnel.bank_name}
                  readOnly={readOnly || !isEmployee}
                  onChange={(e) => updatePersonnel("bank_name", e.target.value)}
                />
              </Field>
              <Field id="party-emp-iban" label="شماره شبا">
                <Input
                  id="party-emp-iban"
                  dir="ltr"
                  maxLength={34}
                  value={form.personnel.iban}
                  readOnly={readOnly || !isEmployee}
                  onChange={(e) => updatePersonnel("iban", e.target.value)}
                />
              </Field>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 rounded-control border border-border/70 bg-canvas/40 p-3">
              <Checkbox
                id="party-emp-veteran"
                label="ایثارگر / فرزند ایثارگر"
                checked={form.personnel.is_veteran_or_child}
                disabled={readOnly || !isEmployee}
                onCheckedChange={(v) => updatePersonnel("is_veteran_or_child", Boolean(v))}
              />
              <Checkbox
                id="party-emp-retired"
                label="بازنشسته"
                checked={form.personnel.is_retired}
                disabled={readOnly || !isEmployee}
                onCheckedChange={(v) => updatePersonnel("is_retired", Boolean(v))}
              />
              <Checkbox
                id="party-emp-science"
                label="کارکنان پارک علم و فناوری"
                checked={form.personnel.is_science_park_staff}
                disabled={readOnly || !isEmployee}
                onCheckedChange={(v) => updatePersonnel("is_science_park_staff", Boolean(v))}
              />
              <Checkbox
                id="party-emp-underdev"
                label="منطقه کمتر توسعه‌یافته"
                checked={form.personnel.is_underdeveloped_region}
                disabled={readOnly || !isEmployee}
                onCheckedChange={(v) => updatePersonnel("is_underdeveloped_region", Boolean(v))}
              />
            </div>
          </div>
        )}
      </WizardStepPanel>

      <FormMessage error>{clientError || error}</FormMessage>

      {!readOnly && (
        <WizardActions
          isFirstStep={isFirstStep}
          isLastStep={!isFirstStep || !isEmployee}
          onPrev={() => setStep("identity")}
          nextLabel="مرحلهٔ بعد (اطلاعات پرسنلی)"
          nextDisabled={!canProceed}
          submitLabel="ذخیره"
          busy={busy}
          submitDisabled={!canProceed}
        />
      )}
    </Form>
  );
}

export function CounterpartyEditor({
  row,
  readOnly,
  busy,
  error,
  onClose,
  onSave,
}: {
  row?: Counterparty;
  readOnly: boolean;
  busy: boolean;
  error?: string;
  onClose: () => void;
  onSave: (form: CounterpartyForm) => void;
}) {
  return (
    <Drawer
      open
      onOpenChange={onClose}
      title={row ? (readOnly ? "جزئیات طرف‌حساب" : "ویرایش طرف‌حساب") : "طرف‌حساب جدید"}
    >
      <CounterpartyFormBody
        row={row}
        readOnly={readOnly}
        busy={busy}
        error={error}
        onSave={onSave}
      />
    </Drawer>
  );
}
