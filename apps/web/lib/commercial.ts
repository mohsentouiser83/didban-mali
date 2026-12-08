export const counterpartyEntityKindOptions = [
  { value: "natural_person", label: "حقیقی" },
  { value: "legal_entity", label: "حقوقی" },
  { value: "partnership", label: "مشارکت" },
] as const;
export type CounterpartyEntityKind = typeof counterpartyEntityKindOptions[number]["value"];
export function counterpartyEntityKindLabel(kind?: string | null) {
  const value = kind === "other" ? "partnership" : kind;
  return counterpartyEntityKindOptions.find((option) => option.value === value)?.label ?? "—";
}

export function counterpartyNationalIdLabel(kind?: string | null) {
  if (kind === "natural_person") return "کد ملی";
  if (kind === "legal_entity") return "شناسه ملی";
  return "شناسه ملی ثبت‌شده";
}

export function normalizeDigits(value: string): string {
  return value
    .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660));
}

export function isValidIranianNationalId(raw: string): boolean {
  const code = normalizeDigits(raw).trim();
  if (!/^\d{10}$/.test(code)) return false;
  if (/^(\d)\1{9}$/.test(code)) return false;
  let sum = 0;
  for (let i = 0; i < 9; i += 1) {
    sum += Number(code[i]) * (10 - i);
  }
  const rem = sum % 11;
  const check = rem < 2 ? rem : 11 - rem;
  return Number(code[9]) === check;
}

export interface PersonnelDetails {
  employee_id?: string;
  employee_code: string;
  first_name?: string;
  last_name?: string;
  identity_type: "national_id" | "foreign_national_id";
  father_name: string;
  birth_date: string;
  hire_date: string;
  insurance_number: string;
  iban: string;
  bank_name: string;
  account_number: string;
  job_title: string;
  department: string;
  marital_status: "single" | "married";
  children_count: number;
  is_veteran_or_child: boolean;
  is_foreign_national: boolean;
  is_science_park_staff: boolean;
  has_disability_charge: boolean;
  is_underdeveloped_region: boolean;
  is_retired: boolean;
}

export const counterpartyTypeOptions = [
  { value: "supplier", label: "تأمین‌کننده" },
  { value: "customer", label: "مشتری" },
  { value: "employee", label: "کارمند" },
  { value: "other", label: "سایر" },
] as const;
export type CounterpartyType = typeof counterpartyTypeOptions[number]["value"];
export function counterpartyTypeLabel(type: CounterpartyType) {
  return counterpartyTypeOptions.find((option) => option.value === type)?.label ?? "—";
}

export interface CounterpartyForm {
  type: CounterpartyType | "";
  entity_kind: CounterpartyEntityKind;
  roles: CounterpartyType[];
  name: string;
  national_id: string;
  economic_code: string;
  registration_number: string;
  postal_code: string;
  email: string;
  phone: string;
  address: string;
  credit_limit_irr: string;
  active: boolean;
  personnel: PersonnelDetails;
}

export type Counterparty = Omit<
  CounterpartyForm,
  "type" | "entity_kind" | "roles" | "national_id" | "economic_code" | "registration_number" | "postal_code" | "email" | "phone" | "address" | "credit_limit_irr" | "personnel"
> & {
  type: CounterpartyType;
  id: string;
  code: string;
  version: number;
  entity_kind?: CounterpartyEntityKind | "other";
  roles?: CounterpartyType[];
  national_id: string | null;
  economic_code: string | null;
  registration_number?: string | null;
  postal_code?: string | null;
  email?: string | null;
  phone: string | null;
  address: string | null;
  credit_limit_irr: string | null;
  personnel?: Partial<PersonnelDetails> | null;
};

export function counterpartyFormKind(row?: Counterparty): CounterpartyEntityKind {
  if (!row) return "natural_person";
  if (row.entity_kind === "other") return "partnership";
  return row.entity_kind ?? "partnership";
}

export function counterpartyForm(row?: Counterparty): CounterpartyForm {
  const roles = row?.roles?.length ? row.roles : (row?.type ? [row.type] : []);
  return {
    name: row?.name ?? "",
    type: row?.type ?? "",
    entity_kind: counterpartyFormKind(row),
    roles,
    national_id: row?.national_id ?? "",
    economic_code: row?.economic_code ?? "",
    registration_number: row?.registration_number ?? "",
    postal_code: row?.postal_code ?? "",
    email: row?.email ?? "",
    phone: row?.phone ?? "",
    address: row?.address ?? "",
    credit_limit_irr: row?.credit_limit_irr ?? "",
    active: row?.active ?? true,
    personnel: {
      employee_code: row?.personnel?.employee_code ?? "",
      identity_type: row?.personnel?.identity_type ?? "national_id",
      father_name: row?.personnel?.father_name ?? "",
      birth_date: row?.personnel?.birth_date ?? "",
      hire_date: row?.personnel?.hire_date ?? "",
      insurance_number: row?.personnel?.insurance_number ?? "",
      iban: row?.personnel?.iban ?? "",
      bank_name: row?.personnel?.bank_name ?? "",
      account_number: row?.personnel?.account_number ?? "",
      job_title: row?.personnel?.job_title ?? "",
      department: row?.personnel?.department ?? "",
      marital_status: row?.personnel?.marital_status ?? "single",
      children_count: row?.personnel?.children_count ?? 0,
      is_veteran_or_child: row?.personnel?.is_veteran_or_child ?? false,
      is_foreign_national: row?.personnel?.is_foreign_national ?? false,
      is_science_park_staff: row?.personnel?.is_science_park_staff ?? false,
      has_disability_charge: row?.personnel?.has_disability_charge ?? false,
      is_underdeveloped_region: row?.personnel?.is_underdeveloped_region ?? false,
      is_retired: row?.personnel?.is_retired ?? false,
    },
  };
}

export function normalizeCounterpartyPayload(form: CounterpartyForm, row?: Counterparty) {
  const { entity_kind, national_id, economic_code, personnel, ...fields } = form;
  const roles = fields.roles.length ? fields.roles : (fields.type ? [fields.type] : []);
  const type = fields.type || (roles.length === 1 ? roles[0] : "other");
  const kindChanged = !row || entity_kind !== counterpartyFormKind(row);
  const nationalId = entity_kind === "partnership" ? null : normalizeDigits(national_id).trim() || null;
  const economicCode = economic_code.trim() || null;
  return {
    ...fields,
    type,
    roles,
    name: fields.name.trim(),
    ...(kindChanged ? { entity_kind, national_id: nationalId } : {}),
    ...(!kindChanged && entity_kind !== "partnership" && nationalId !== row?.national_id ? { national_id: nationalId } : {}),
    ...(!row || economicCode !== row.economic_code ? { economic_code: economicCode } : {}),
    registration_number: fields.registration_number.trim() || null,
    postal_code: fields.postal_code.trim() || null,
    email: fields.email.trim() || null,
    phone: fields.phone.trim() || null,
    address: fields.address.trim() || null,
    credit_limit_irr: fields.credit_limit_irr || null,
    ...(roles.includes("employee") && {
      personnel: {
        employee_code: personnel.employee_code.trim() || null,
        identity_type: personnel.identity_type,
        father_name: personnel.father_name.trim() || null,
        birth_date: personnel.birth_date || null,
        hire_date: personnel.hire_date || null,
        insurance_number: personnel.insurance_number.trim() || null,
        iban: personnel.iban.trim() || null,
        bank_name: personnel.bank_name.trim() || null,
        account_number: personnel.account_number.trim() || null,
        job_title: personnel.job_title.trim() || null,
        department: personnel.department.trim() || null,
        marital_status: personnel.marital_status,
        children_count: Number(personnel.children_count) || 0,
        is_veteran_or_child: personnel.is_veteran_or_child,
        is_foreign_national: personnel.is_foreign_national,
        is_science_park_staff: personnel.is_science_park_staff,
        has_disability_charge: personnel.has_disability_charge,
        is_underdeveloped_region: personnel.is_underdeveloped_region,
        is_retired: personnel.is_retired,
      },
    }),
  };
}

export interface ProformaLineForm {
  key: number;
  item_id: string;
  description: string;
  quantity: string;
  unit_price: string;
  discount: string;
  discount_calc_type?: "fixed" | "percent";
  discount_rate_pct?: string;
}

export interface ProformaAdditionForm {
  key: number;
  template_id?: string | null;
  title: string;
  calc_type: "percent" | "fixed";
  rate_pct: string;
  amount: string;
  account_id?: string | null;
}

export interface ProformaForm {
  direction: "sale" | "purchase";
  date: string;
  expiry_date: string;
  party_id: string;
  currency: "IRR" | "TOMAN";
  invoice_discount: string;
  invoice_discount_calc_type?: "fixed" | "percent";
  invoice_discount_rate_pct?: string;
  additions?: ProformaAdditionForm[];
  terms: string;
  lines: ProformaLineForm[];
}

export type Proforma = Omit<ProformaForm, "lines" | "expiry_date" | "terms" | "additions"> & {
  number: string;
  id: string;
  version: number;
  expiry_date: string | null;
  terms: string | null;
  total_amount: string;
  invoice_discount?: string;
  additions_total_irr?: string;
  additions?: Array<{
    template_id: string | null;
    title: string;
    calc_type: "percent" | "fixed";
    rate_pct: string;
    amount_irr: string;
    account_id: string | null;
  }>;
  status: string;
  party_name?: string | null;
  party_code?: string | null;
  converted_operation_id?: string | null;
  converted_draft_id?: string | null;
  converted_document_id?: string | null;
  converted_document_number?: string | null;
  converted_document_status?: string | null;
  lines: (Omit<ProformaLineForm, "key" | "quantity" | "item_id"> & {
    line_id: string;
    item_id: string | null;
    line_kind?: "goods" | "service";
    quantity: number;
    total: string;
  })[];
};
