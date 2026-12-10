"use client";

import { useState } from "react";
import { useWorkspace } from "./workspace";
import { useResource } from "./use-resource";
import { useCommand } from "./use-command";
import { usePayrollAccess } from "./use-payroll-access";

export type PayrollRateStatus = "draft" | "verified" | "superseded" | string;

export interface PayrollTaxBracket {
  lower: string;
  upper: string;
  rate: string;
}

export const PAYROLL_MONEY_FIELDS = [
  "daily_min_wage",
  "monthly_grocery_allowance",
  "monthly_housing_allowance",
  "monthly_marital_allowance",
  "monthly_child_allowance_per_child",
  "daily_tenure_base",
  "insurance_ceiling",
  "tax_exempt_threshold_monthly",
] as const;

export const PAYROLL_FACTOR_FIELDS = [
  "insurance_ceiling_multiplier",
  "employee_insurance_rate",
  "employer_insurance_rate",
  "unemployment_insurance_rate",
  "standard_monthly_hours",
  "overtime_multiplier",
] as const;

export type PayrollMoneyField = (typeof PAYROLL_MONEY_FIELDS)[number];
export type PayrollFactorField = (typeof PAYROLL_FACTOR_FIELDS)[number];
export type PayrollRateField = PayrollMoneyField | PayrollFactorField;

export const PAYROLL_RATE_FIELD_LABELS: Record<PayrollRateField, string> = {
  daily_min_wage: "حداقل مزد روزانه (ریال)",
  monthly_grocery_allowance: "بن خواربار ماهانه (ریال)",
  monthly_housing_allowance: "کمک‌هزینهٔ مسکن ماهانه (ریال)",
  monthly_marital_allowance: "حق تأهل ماهانه (ریال)",
  monthly_child_allowance_per_child: "حق اولاد ماهانه برای هر فرزند (ریال)",
  daily_tenure_base: "پایهٔ سنوات روزانه (ریال)",
  insurance_ceiling: "سقف دستمزد مشمول بیمه (ریال)",
  tax_exempt_threshold_monthly: "سقف معافیت مالیات ماهانه (ریال)",
  insurance_ceiling_multiplier: "ضریب سقف بیمه نسبت به حداقل مزد",
  employee_insurance_rate: "نرخ بیمهٔ سهم کارمند",
  employer_insurance_rate: "نرخ بیمهٔ سهم کارفرما",
  unemployment_insurance_rate: "نرخ بیمهٔ بیکاری",
  standard_monthly_hours: "ساعت کار استاندارد ماهانه",
  overtime_multiplier: "ضریب اضافه‌کاری",
};

export interface PayrollRateSet extends Record<PayrollRateField, string> {
  id: string;
  company_id: string;
  jalali_year: number;
  effective_from: string;
  tax_brackets_monthly: PayrollTaxBracket[];
  source_reference: string;
  status: PayrollRateStatus;
  verified_by: string | null;
  verified_at: string | null;
  created_by: string | null;
  notes: string | null;
  version: number;
}

export interface PayrollRateReminder {
  in_window: boolean;
  show_next_year_reminder: boolean;
  target_jalali_year: number;
  message: string | null;
}

export interface PayrollRatesResponse {
  items: PayrollRateSet[];
  reminder: PayrollRateReminder;
  disclaimer: string;
}

export interface PayrollRateFormValue extends Record<PayrollRateField, string> {
  jalali_year: string;
  effective_from: string;
  tax_brackets_monthly: PayrollTaxBracket[];
  source_reference: string;
  notes: string;
}

/** Strip trailing fractional zeros that NUMERIC(38,6) adds ("1000.000000" → "1000"). */
export function trimDecimal(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "";
  const text = String(value).trim();
  if (!text.includes(".")) return text;
  return text.replace(/0+$/, "").replace(/\.$/, "");
}

export function emptyRateForm(year?: number): PayrollRateFormValue {
  return {
    jalali_year: year ? String(year) : "",
    effective_from: "",
    daily_min_wage: "",
    monthly_grocery_allowance: "0",
    monthly_housing_allowance: "0",
    monthly_marital_allowance: "0",
    monthly_child_allowance_per_child: "0",
    daily_tenure_base: "0",
    insurance_ceiling: "0",
    tax_exempt_threshold_monthly: "0",
    insurance_ceiling_multiplier: "7",
    employee_insurance_rate: "0.07",
    employer_insurance_rate: "0.20",
    unemployment_insurance_rate: "0.03",
    standard_monthly_hours: "220",
    overtime_multiplier: "1.4",
    tax_brackets_monthly: [],
    source_reference: "",
    notes: "",
  };
}

export function rateSetToForm(item: PayrollRateSet): PayrollRateFormValue {
  const form = emptyRateForm(item.jalali_year);
  form.effective_from = item.effective_from;
  for (const key of [...PAYROLL_MONEY_FIELDS, ...PAYROLL_FACTOR_FIELDS]) {
    form[key] = trimDecimal(item[key]);
  }
  form.tax_brackets_monthly = (item.tax_brackets_monthly || []).map((bracket) => ({
    lower: trimDecimal(bracket.lower),
    upper: trimDecimal(bracket.upper),
    rate: trimDecimal(bracket.rate),
  }));
  form.source_reference = item.source_reference || "";
  form.notes = item.notes || "";
  return form;
}

export function rateFormBody(form: PayrollRateFormValue) {
  const body: Record<string, unknown> = {
    jalali_year: Number(form.jalali_year),
    effective_from: form.effective_from,
    tax_brackets_monthly: form.tax_brackets_monthly
      .filter((b) => b.lower.trim() || b.upper.trim() || b.rate.trim())
      .map((b) => ({ lower: b.lower.trim(), upper: b.upper.trim(), rate: b.rate.trim() })),
    source_reference: form.source_reference.trim(),
    notes: form.notes.trim() || null,
  };
  for (const key of [...PAYROLL_MONEY_FIELDS, ...PAYROLL_FACTOR_FIELDS]) {
    body[key] = form[key].trim() || "0";
  }
  return body;
}

const IMPORT_META_KEYS = new Set([
  "jalali_year",
  "effective_from",
  "source_reference",
  "signature",
  "status",
  "id",
  "company_id",
  "version",
  "verified_by",
  "verified_at",
  "created_by",
]);

export type ImportParseResult =
  | { ok: true; body: Record<string, unknown> }
  | { ok: false; message: string };

/** Parse an uploaded JSON rate file into the import-draft request body. */
export function parseRateImport(text: string): ImportParseResult {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { ok: false, message: "فایل JSON معتبر نیست." };
  }
  let item: unknown = parsed;
  if (parsed && typeof parsed === "object" && !Array.isArray(parsed) && Array.isArray((parsed as { items?: unknown }).items)) {
    item = (parsed as { items: unknown[] }).items;
  }
  if (Array.isArray(item)) {
    if (item.length !== 1) {
      return { ok: false, message: "هر فایل باید نرخ‌های فقط یک سال را داشته باشد." };
    }
    item = item[0];
  }
  if (!item || typeof item !== "object") {
    return { ok: false, message: "ساختار فایل نرخ‌ها شناخته نشد." };
  }
  const record = item as Record<string, unknown>;
  const year = Number(record.jalali_year);
  if (!Number.isInteger(year) || year < 1300 || year > 1500) {
    return { ok: false, message: "سال شمسی نرخ‌ها در فایل مشخص نیست." };
  }
  const source =
    record.rates && typeof record.rates === "object" && !Array.isArray(record.rates)
      ? (record.rates as Record<string, unknown>)
      : record;
  const rates: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(source)) {
    if (!IMPORT_META_KEYS.has(key)) rates[key] = value;
  }
  const body: Record<string, unknown> = {
    jalali_year: year,
    source_reference: typeof record.source_reference === "string" ? record.source_reference.slice(0, 300) : "",
    rates,
  };
  if (typeof record.effective_from === "string" && record.effective_from) {
    body.effective_from = record.effective_from;
  }
  if (typeof record.signature === "string" && record.signature) {
    body.signature = record.signature;
  }
  return { ok: true, body };
}

export function usePayrollRates() {
  const workspace = useWorkspace();
  const access = usePayrollAccess(workspace);
  const canManage = access.canView && access.canManageRates;
  const resource = useResource<PayrollRatesResponse>(
    access.canView ? workspace.companyPath("payroll/rates") : null,
  );
  const command = useCommand();

  const [drawer, setDrawer] = useState<"edit" | "view" | "verify" | "import" | null>(null);
  const [selected, setSelected] = useState<PayrollRateSet | null>(null);
  const [form, setForm] = useState<PayrollRateFormValue>(emptyRateForm());
  const [verifySource, setVerifySource] = useState("");
  const [verifyConfirmed, setVerifyConfirmed] = useState(false);
  const [importError, setImportError] = useState<string>();

  const items = resource.data?.items ?? [];
  const reminder = resource.data?.reminder;

  function close() {
    if (command.busy) return;
    setDrawer(null);
    setSelected(null);
    setImportError(undefined);
    command.clearError();
  }

  function openCreate() {
    command.clearError();
    setSelected(null);
    setForm(emptyRateForm(reminder?.show_next_year_reminder ? reminder.target_jalali_year : undefined));
    setDrawer("edit");
  }

  function openEdit(item: PayrollRateSet) {
    command.clearError();
    setSelected(item);
    setForm(rateSetToForm(item));
    setDrawer("edit");
  }

  function openView(item: PayrollRateSet) {
    command.clearError();
    setSelected(item);
    setDrawer("view");
  }

  function openVerify(item: PayrollRateSet) {
    command.clearError();
    setSelected(item);
    setVerifySource(item.source_reference || "");
    setVerifyConfirmed(false);
    setDrawer("verify");
  }

  function openImport() {
    command.clearError();
    setImportError(undefined);
    setDrawer("import");
  }

  function done() {
    resource.refresh();
    setDrawer(null);
    setSelected(null);
  }

  function save() {
    const body = rateFormBody(form);
    if (selected) {
      void command.run(
        workspace.companyPath(`payroll/rates/${selected.id}`),
        { method: "PATCH", body, version: selected.version },
        done,
        "پیش‌نویس نرخ‌ها ذخیره شد.",
      );
    } else {
      void command.run(
        workspace.companyPath("payroll/rates"),
        { body },
        done,
        "پیش‌نویس نرخ‌ها ایجاد شد.",
      );
    }
  }

  function verify() {
    if (!selected || !verifyConfirmed) return;
    void command.run(
      workspace.companyPath(`payroll/rates/${selected.id}/verify`),
      {
        body: {
          expected_version: selected.version,
          source_reference: verifySource.trim() || null,
        },
      },
      done,
      "نرخ‌ها تأیید شد.",
    );
  }

  async function importFile(file: File) {
    setImportError(undefined);
    const result = parseRateImport(await file.text());
    if (!result.ok) {
      setImportError(result.message);
      return;
    }
    void command.run(
      workspace.companyPath("payroll/rates/import-draft"),
      { body: result.body },
      done,
      "پیش‌نویس نرخ‌ها از فایل ساخته شد. پیش از استفاده آن را بررسی و تأیید کنید.",
    );
  }

  return {
    workspace,
    access,
    canManage,
    resource,
    items,
    reminder,
    disclaimer: resource.data?.disclaimer,
    command,
    drawer,
    selected,
    form,
    setForm,
    verifySource,
    setVerifySource,
    verifyConfirmed,
    setVerifyConfirmed,
    importError,
    close,
    openCreate,
    openEdit,
    openView,
    openVerify,
    openImport,
    save,
    verify,
    importFile,
  };
}
