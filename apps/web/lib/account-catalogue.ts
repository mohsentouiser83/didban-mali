import type { ParsedTableImport } from "@/components/ui/table-import-dialog";
import type { AccountNature, LedgerAccount } from "./accounting";
import { asciiDigits } from "./utils";

export type AccountLevel = "group" | "general" | "subsidiary" | "detail";
export const ACCOUNT_LEVEL_OPTIONS: { value: AccountLevel; label: string }[] = [
  { value: "group", label: "گروه" },
  { value: "general", label: "کل" },
  { value: "subsidiary", label: "معین" },
  { value: "detail", label: "تفصیلی" },
];
export const accountLevelLabel = (level?: string | null) =>
  ACCOUNT_LEVEL_OPTIONS.find((option) => option.value === level)?.label || "تعیین‌نشده";
export function normalizeAccountSearch(value: string) {
  return asciiDigits(value)
    .replace(/ي/g, "ی")
    .replace(/ك/g, "ک")
    .replace(/[\u200c\s]+/g, " ")
    .trim()
    .toLowerCase();
}
export const parentAccountLevel = (level: string): AccountLevel | null =>
  level === "detail"
    ? "subsidiary"
    : level === "subsidiary"
      ? "general"
      : level === "general"
        ? "group"
        : null;

export const childAccountLevel = (level?: string | null): AccountLevel | null =>
  level === "group"
    ? "general"
    : level === "general"
      ? "subsidiary"
      : level === "subsidiary"
        ? "detail"
        : null;

export function inheritedAccountDefaults(
  accounts: Pick<LedgerAccount, "id" | "parent_id" | "nature" | "role">[],
  startAccountId?: string | null,
): { nature: AccountNature; role: string } {
  const byId = new Map(accounts.map((account) => [account.id, account]));
  const visited = new Set<string>();
  let nature: AccountNature | undefined;
  let role = "";
  let currentId = startAccountId || "";
  while (currentId && !visited.has(currentId)) {
    visited.add(currentId);
    const current = byId.get(currentId);
    if (!current) break;
    if (nature === undefined && current.nature) {
      nature = current.nature;
    }
    if (!role && current.role) {
      role = current.role;
    }
    if (nature !== undefined && role) break;
    currentId = current.parent_id || "";
  }
  return { nature: nature ?? "debit", role };
}

export interface AccountTreeRow {
  account: LedgerAccount;
  depth: number;
  hasChildren: boolean;
  childCount: number;
  expanded: boolean;
  childLevel: AccountLevel | null;
}

export function buildAccountTreeRows(
  accounts: LedgerAccount[],
  collapsedIds: ReadonlySet<string>,
): AccountTreeRow[] {
  const byId = new Map(accounts.map((account) => [account.id, account]));
  const childrenMap = new Map<string, LedgerAccount[]>();
  const roots: LedgerAccount[] = [];

  for (const account of accounts) {
    const parentId = account.parent_id;
    if (parentId && parentId !== account.id && byId.has(parentId)) {
      const list = childrenMap.get(parentId) ?? [];
      list.push(account);
      childrenMap.set(parentId, list);
    } else {
      roots.push(account);
    }
  }

  const byCode = (a: LedgerAccount, b: LedgerAccount) =>
    a.code.localeCompare(b.code, "en", { numeric: true });
  roots.sort(byCode);
  for (const list of childrenMap.values()) {
    list.sort(byCode);
  }

  const rows: AccountTreeRow[] = [];
  const visited = new Set<string>();

  function visit(account: LedgerAccount, depth: number) {
    if (visited.has(account.id)) return;
    visited.add(account.id);
    const children = childrenMap.get(account.id) ?? [];
    const hasChildren = children.length > 0;
    const expanded = !collapsedIds.has(account.id);
    rows.push({
      account,
      depth,
      hasChildren,
      childCount: children.length,
      expanded,
      childLevel: childAccountLevel(account.level),
    });
    if (hasChildren && expanded) {
      for (const child of children) {
        visit(child, depth + 1);
      }
    }
  }

  for (const root of roots) {
    visit(root, 0);
  }
  return rows;
}

export function accountPostableStatus(
  account: Pick<LedgerAccount, "active" | "level" | "has_children" | "postable">,
): { postable: boolean; label: string } {
  if (!account.active) {
    return {
      postable: false,
      label: "غیرقابل ثبت (غیرفعال)",
    };
  }
  if (account.level === "group") {
    return {
      postable: false,
      label: "غیرقابل ثبت (گروه)",
    };
  }
  if (account.has_children || account.postable === false) {
    return {
      postable: false,
      label: "غیرقابل ثبت (دارای زیرمجموعه)",
    };
  }
  return { postable: true, label: "قابل ثبت سند" };
}

export function isAccountPostable(account: Pick<LedgerAccount, "active" | "level" | "has_children" | "postable">): boolean {
  return accountPostableStatus(account).postable;
}

export function suggestAccountCode(
  accounts: Pick<LedgerAccount, "id" | "code">[],
  level: string,
  parentId?: string | null,
): string {
  const existing = new Set(accounts.map((a) => a.code));
  if (level === "group") {
    const nums = accounts
      .map((a) => a.code)
      .filter((code) => /^[0-9]{2}$/.test(code))
      .map((code) => Number(code));
    const start = nums.length ? Math.max(...nums) + 1 : 1;
    for (let n = start; n <= 99; n++) {
      const candidate = String(n).padStart(2, "0");
      if (!existing.has(candidate)) return candidate;
    }
    for (let n = 1; n < start; n++) {
      const candidate = String(n).padStart(2, "0");
      if (!existing.has(candidate)) return candidate;
    }
    return "";
  }
  if (level === "detail" && !parentId) {
    let nextCode = 1001;
    while (existing.has(String(nextCode))) nextCode++;
    return String(nextCode);
  }
  const parent = accounts.find((a) => a.id === parentId);
  if (!parent) return "";
  const parentExpectedLen = level === "general" ? 2 : level === "subsidiary" ? 4 : level === "detail" ? 6 : 0;
  if (!parentExpectedLen || !new RegExp(`^[0-9]{${parentExpectedLen}}$`).test(parent.code)) {
    return "";
  }
  const prefix = parent.code;
  const targetLen = prefix.length + 2;
  const nums = accounts
    .map((a) => a.code)
    .filter((code) => code.startsWith(prefix) && code.length === targetLen && /^[0-9]+$/.test(code.slice(prefix.length)))
    .map((code) => Number(code.slice(prefix.length)));
  const start = nums.length ? Math.max(...nums) + 1 : 1;
  for (let n = start; n <= 99; n++) {
    const candidate = `${prefix}${String(n).padStart(2, "0")}`;
    if (!existing.has(candidate)) return candidate;
  }
  for (let n = 1; n < start; n++) {
    const candidate = `${prefix}${String(n).padStart(2, "0")}`;
    if (!existing.has(candidate)) return candidate;
  }
  if (level === "detail") {
    for (let n = 100; n <= 999; n++) {
      const candidate = `${prefix}${String(n).padStart(3, "0")}`;
      if (!existing.has(candidate)) return candidate;
    }
  }
  return "";
}

export function validateAccountCodePattern(
  code: string,
  level: string,
  parentCode?: string | null,
): string | undefined {
  const trimmed = code.trim();
  if (!trimmed) return "کد حساب لازم است.";
  if (level === "group") {
    return /^[0-9]{2}$/.test(trimmed) ? undefined : "کد گروه باید دقیقاً ۲ رقم عددی باشد (مثلاً 11).";
  }
  if (level === "general") {
    if (!/^[0-9]{4}$/.test(trimmed) || (parentCode && !trimmed.startsWith(parentCode))) {
      return "کد کل باید دقیقاً ۴ رقم عددی باشد و با کد گروه بالادست شروع شود.";
    }
    return undefined;
  }
  if (level === "subsidiary") {
    if (!/^[0-9]{6}$/.test(trimmed) || (parentCode && !trimmed.startsWith(parentCode))) {
      return "کد معین باید دقیقاً ۶ رقم عددی باشد و با کد کل بالادست شروع شود.";
    }
    return undefined;
  }
  if (level === "detail") {
    if (!parentCode) {
      if (!/^[0-9]{4,12}$/.test(trimmed)) return "کد تفصیلی شناور باید ۴ تا ۱۲ رقم عددی باشد.";
      return undefined;
    }
    if (!/^[0-9]{8,12}$/.test(trimmed)) return "کد تفصیلی باید ۸ تا ۱۲ رقم عددی باشد.";
    if (!trimmed.startsWith(parentCode))
      return "کد تفصیلی باید با کد معین بالادست شروع شود.";
    return undefined;
  }
  return undefined;
}

export const TREASURY_ROLES = ["bank", "cash", "petty_cash", "cash_bank"] as const;
export type TreasuryRole = (typeof TREASURY_ROLES)[number];

export const TEMPORARY_ACCOUNT_ROLES = new Set([
  "revenue",
  "expense",
  "inventory_nrv_expense",
  "inventory_nrv_recovery",
]);

const ASSET_ACCOUNT_ROLES = new Set([
  "bank",
  "cash",
  "petty_cash",
  "cash_bank",
  "trade_receivable",
  "debtors",
  "notes_receivable",
  "vat_purchase_receivable",
  "asset",
  "current_asset",
  "fixed_asset",
  "other_asset",
  "inventory_nrv_allowance",
]);

const LIABILITY_ACCOUNT_ROLES = new Set([
  "trade_payable",
  "creditors",
  "notes_payable",
  "payroll_payable",
  "insurance_payable",
  "payroll_tax_payable",
  "other_payroll_deductions",
  "vat_sale_payable",
  "other_liability",
]);

export type AccountClosingGroup =
  | "سود و زیان"
  | "دارایی"
  | "بدهی"
  | "حقوق صاحبان سرمایه"
  | "افتتاحیه و اختتامیه"
  | "حساب‌های انتظامی";

export function accountClosingGroup(role?: string | null): AccountClosingGroup | null {
  if (!role || role === "unassigned") return null;
  if (role === "memo") return "حساب‌های انتظامی";
  if (role === "opening_closing") return "افتتاحیه و اختتامیه";
  if (TEMPORARY_ACCOUNT_ROLES.has(role) || role === "profit_loss") return "سود و زیان";
  if (ASSET_ACCOUNT_ROLES.has(role)) return "دارایی";
  if (LIABILITY_ACCOUNT_ROLES.has(role)) return "بدهی";
  if (role === "equity") return "حقوق صاحبان سرمایه";
  return null;
}

export const ACCOUNT_ROLE_OPTIONS = [
  { value: "unassigned", label: "بدون نقش" },
  { value: "profit_loss", label: "سود و زیانی (موقت)" },
  { value: "debtors", label: "بدهکاران" },
  { value: "creditors", label: "بستانکاران" },
  { value: "current_asset", label: "دارایی جاری" },
  { value: "fixed_asset", label: "دارایی ثابت" },
  { value: "equity", label: "حقوق صاحبان سرمایه" },
  { value: "opening_closing", label: "افتتاحیه و اختتامیه" },
];

const LEGACY_ACCOUNT_ROLE_LABELS: Record<string, string> = {
  revenue: "درآمد (سود و زیان)",
  expense: "هزینه (سود و زیان)",
  bank: "بانک (دارایی)",
  cash: "صندوق (دارایی)",
  petty_cash: "تنخواه‌گردان (دارایی)",
  cash_bank: "موجودی نقد و بانک (دارایی)",
  trade_receivable: "مطالبات تجاری (دارایی)",
  notes_receivable: "اسناد دریافتنی (دارایی)",
  vat_purchase_receivable: "مالیات بر ارزش افزوده خرید (دارایی)",
  asset: "دارایی",
  other_asset: "سایر دارایی‌ها (دارایی)",
  trade_payable: "بدهی تجاری (بدهی)",
  notes_payable: "اسناد پرداختنی (بدهی)",
  payroll_payable: "حقوق پرداختنی (بدهی)",
  insurance_payable: "بیمه پرداختنی (بدهی)",
  payroll_tax_payable: "مالیات حقوق پرداختنی (بدهی)",
  other_payroll_deductions: "سایر کسورات پرداختنی (بدهی)",
  vat_sale_payable: "مالیات بر ارزش افزوده فروش (بدهی)",
  other_liability: "سایر بدهی‌ها (بدهی)",
  memo: "حساب‌های انتظامی",
  inventory_nrv_allowance: "ذخیره کاهش ارزش موجودی (دارایی - D35)",
  inventory_nrv_expense: "هزینه کاهش ارزش موجودی (سود و زیان - D35)",
  inventory_nrv_recovery: "برگشت ذخیره کاهش ارزش موجودی (سود و زیان - D35)",
};

export function visibleAccountRoleOptions(
  _businessMode?: "trading" | "service",
  currentRole?: string | null,
) {
  if (
    currentRole &&
    currentRole !== "unassigned" &&
    !ACCOUNT_ROLE_OPTIONS.some((opt) => opt.value === currentRole)
  ) {
    return [
      ...ACCOUNT_ROLE_OPTIONS,
      { value: currentRole, label: accountRoleLabel(currentRole) },
    ];
  }
  return ACCOUNT_ROLE_OPTIONS;
}

export function treasuryRoleLabel(role?: string | null): string {
  if (role === "bank") return "بانک";
  if (role === "cash") return "صندوق";
  if (role === "petty_cash") return "تنخواه";
  if (role === "cash_bank") return "نقد و بانک";
  return "";
}

export function accountRoleLabel(role?: string | null): string {
  if (!role || role === "unassigned") return "بدون نقش";
  const match = ACCOUNT_ROLE_OPTIONS.find((opt) => opt.value === role);
  return match?.label || LEGACY_ACCOUNT_ROLE_LABELS[role] || role;
}

export function isTreasuryAccount(account: { role?: string | null; name: string; code?: string }): boolean {
  if (account.role && (TREASURY_ROLES as readonly string[]).includes(account.role)) {
    return true;
  }
  const name = (account.name || "").toLowerCase();
  return name.includes("بانک") || name.includes("صندوق") || name.includes("تنخواه");
}

export function isTreasuryRoleKey(roleKey: string): boolean {
  return ["bank_a", "bank_b", "cash_bank", "bank", "cash", "petty_cash"].includes(roleKey);
}

/** Preserve text codes, explicit levels and batch parent references from uploaded tables. */
export function accountImportRows(parsed: ParsedTableImport) {
  const headers = parsed.headers.map((header) => header.trim().toLowerCase());
  const column = (aliases: string[]) => headers.findIndex((header) => aliases.includes(header));
  const codeIndex = column(["کد حساب", "کد", "code"]);
  const nameIndex = column(["نام حساب", "عنوان حساب", "نام", "عنوان", "شرح حساب", "name", "title"]);
  const natureIndex = column(["ماهیت", "ماهیت حساب", "nature"]);
  const levelIndex = column(["سطح", "سطح حساب", "level"]);
  const parentIndex = column(["کد بالادست", "کد حساب بالادست", "parent_code"]);
  if (codeIndex < 0 || nameIndex < 0) throw new Error("ستون کد حساب و نام حساب لازم است.");
  return parsed.rows.map((row) => {
    const text = (index: number) => index < 0 ? "" : String(row[index] ?? "").trim();
    const rawNature = text(natureIndex).toLowerCase();
    const nature: AccountNature = /بستان|credit/.test(rawNature) ? "credit"
      : /شناور|float/.test(rawNature) ? "floating"
        : /خنثی|بدون|none/.test(rawNature) ? "none" : "debit";
    const level = text(levelIndex);
    const parent = text(parentIndex);
    return {
      code: text(codeIndex), name: text(nameIndex), nature, active: true,
      ...(level ? { level } : {}), ...(parent ? { parent_code: parent } : {}),
    };
  });
}
