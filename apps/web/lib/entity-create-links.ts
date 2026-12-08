export const ENTITY_CREATE_PROPS = {
  account: { createHref: "/settings/accounts", createLabel: "حساب جدید" },
  treasuryAccount: { createHref: "/settings/treasury", createLabel: "حساب خزانه جدید" },
  counterparty: { createHref: "/commercial/counterparties/new", createLabel: "طرف‌حساب جدید" },
  item: { createHref: "/accounting/inventory/items", createLabel: "کالا یا خدمت جدید" },
  warehouse: { createHref: "/accounting/inventory/warehouses", createLabel: "انبار جدید" },
  inventoryUnit: { createHref: "/settings/inventory-units", createLabel: "واحد جدید" },
  dimension: { createHref: "/settings/dimensions", createLabel: "بُعد جدید" },
  period: { createHref: "/settings/periods", createLabel: "دوره مالی جدید" },
  employee: { createHref: "/payroll/employees/new", createLabel: "کارمند جدید" },
  member: { createHref: "/settings/members", createLabel: "افزودن عضو جدید" },
  chequebook: { createHref: "/settings/chequebooks", createLabel: "دسته‌چک جدید" },
} as const;
