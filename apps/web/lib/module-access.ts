export const accessModules = [
  { value: "accounting", label: "حسابداری و کدینگ" },
  { value: "treasury", label: "خزانه و چک" },
  { value: "commercial", label: "بازرگانی و طرف حساب‌ها" },
  { value: "inventory", label: "انبار" },
  { value: "periods", label: "دوره‌های مالی" },
  { value: "payroll", label: "حقوق و دستمزد" },
  { value: "reconciliation", label: "تطبیق" },
  { value: "cashflow", label: "جریان نقد و تسویه‌ها" },
  { value: "moadian", label: "مؤدیان" },
  { value: "documents", label: "فایل‌ها و مدارک" },
  { value: "reports", label: "گزارش‌ها" },
  { value: "settings", label: "تنظیمات شرکت" },
  { value: "assistant", label: "دستیار" },
] as const;

export const accessActions = [
  { value: "view", label: "مشاهده" },
  { value: "create", label: "ایجاد" },
  { value: "edit", label: "ویرایش" },
  { value: "delete", label: "حذف" },
] as const;

export type AccessModule = (typeof accessModules)[number]["value"];
export type AccessAction = (typeof accessActions)[number]["value"];
export type ModuleAccess = Partial<Record<AccessModule, Partial<Record<AccessAction, boolean>>>>;

export function visibleAccessModules(
  company?: { business_mode?: "trading" | "service" } | null,
) {
  return company?.business_mode === "service"
    ? accessModules.filter((item) => item.value !== "inventory")
    : [...accessModules];
}

/** Server default when a member has no explicit override (security.membership): every active member may view; only owner, finance manager and advisor may write. */
export function roleDefaultAllows(role: string, action: AccessAction) {
  if (action === "view") return true;
  return role === "owner" || role === "finance_manager" || role === "advisor";
}

export function effectiveModuleAccess(
  role: string,
  access: ModuleAccess,
  module: AccessModule,
  action: AccessAction,
) {
  const override = access[module]?.[action];
  return {
    allowed: override ?? roleDefaultAllows(role, action),
    explicit: override !== undefined,
  };
}

export const accessPresets = [
  { value: "full", label: "دسترسی کامل", actions: { view: true, create: true, edit: true, delete: true } },
  { value: "view_only", label: "فقط مشاهده", actions: { view: true, create: false, edit: false, delete: false } },
  { value: "none", label: "بدون دسترسی", actions: { view: false, create: false, edit: false, delete: false } },
  { value: "role", label: "طبق نقش", actions: {} },
] as const satisfies readonly { value: string; label: string; actions: Partial<Record<AccessAction, boolean>> }[];

export type AccessPreset = (typeof accessPresets)[number]["value"];

export function applyAccessPreset(
  access: ModuleAccess,
  modules: readonly AccessModule[],
  preset: AccessPreset,
): ModuleAccess {
  const actions = accessPresets.find((item) => item.value === preset)?.actions ?? {};
  const next: ModuleAccess = { ...access };
  for (const item of modules) {
    if (Object.keys(actions).length) next[item] = { ...actions };
    else delete next[item];
  }
  return next;
}

export function countAccessOverrides(access: ModuleAccess) {
  return Object.values(access).reduce(
    (total, actions) => total + Object.values(actions ?? {}).filter((item) => item !== undefined).length,
    0,
  );
}

export function moduleAllows(
  company: { module_access?: ModuleAccess } | null | undefined,
  module: AccessModule,
  action: AccessAction,
  defaultAllowed = true,
) {
  return company?.module_access?.[module]?.[action] ?? defaultAllowed;
}

const routeModules: [string, AccessModule][] = [
  ["/settings/accounts", "accounting"],
  ["/settings/journal-templates", "accounting"],
  ["/settings/treasury", "treasury"],
  ["/settings/chequebooks", "treasury"],
  ["/settings/periods", "periods"],
  ["/settings/payroll-rates", "payroll"],
  ["/settings/documents", "documents"],
  ["/settings/company", "settings"],
  ["/settings/dimensions", "accounting"],
  ["/settings/numbering", "settings"],
  ["/settings/inventory-units", "inventory"],
  ["/accounting/inventory", "inventory"],
  ["/accounting/period-end", "periods"],
  ["/accounting/cheques", "treasury"],
  ["/accounting", "accounting"],
  ["/commercial", "commercial"],
  ["/client-contracts", "commercial"],
  ["/receivables", "commercial"],
  ["/payables", "commercial"],
  ["/reconciliation", "reconciliation"],
  ["/moadian", "moadian"],
  ["/payroll", "payroll"],
  ["/employee-reports", "payroll"],
  ["/cashflow", "cashflow"],
  ["/settlements/new", "treasury"],
  ["/settlements/cheques", "treasury"],
  ["/settlements/petty-cash", "treasury"],
  ["/settlements", "cashflow"],
  ["/reports/processing", "documents"],
  ["/reports", "reports"],
  ["/assistant", "assistant"],
];

export function moduleForPath(path: string) {
  return routeModules.find(([prefix]) => path === prefix || path.startsWith(prefix + "/"))?.[1];
}

export function canViewPath(
  company: (Parameters<typeof moduleAllows>[0] & { business_mode?: "trading" | "service" }) | null | undefined,
  path: string,
) {
  if (path === "/settlements") {
    return moduleAllows(company, "cashflow", "view") || moduleAllows(company, "treasury", "view");
  }
  const accessModule = moduleForPath(path);
  if (company?.business_mode === "service" && accessModule === "inventory") {
    return false;
  }
  if (
    company?.business_mode !== "service" &&
    (path === "/client-contracts" || path === "/settlements/petty-cash")
  ) {
    return false;
  }
  return !accessModule || moduleAllows(company, accessModule, "view");
}
