import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { CounterpartiesView } from "./counterparties-view";
import { ProformaCreateView } from "./proforma-create-view";
import { ProformasView } from "./proformas-view";
import { SalesInvoiceCreateView } from "./sales-invoice-create-view";

let pathname = "/commercial/counterparties";
vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));
vi.mock("@/hooks/workspace", () => ({
  useWorkspace: () => ({
    user: { id: "u1" },
    company: { id: "c1" },
    canWrite: true,
    periodId: "per1",
    companyPath: (resource: string) => `/companies/c1/${resource}`,
  }),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/api")>(),
  api: vi.fn(),
}));

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  vi.mocked(api).mockReset();
  vi.mocked(api).mockImplementation(async (path) =>
    path.endsWith("capabilities")
      ? { can_manage_accounts: true, can_prepare: true }
      : { items: [], total: 0 },
  );
});

afterEach(() => vi.unstubAllGlobals());

it("creates a counterparty without requesting or sending a manual code", async () => {
  pathname = "/commercial/counterparties";
  render(<CounterpartiesView />);
  const empty = await screen.findByText("طرف‌حسابی ثبت نشده است");
  expect(empty.closest("tr")?.parentElement?.tagName).toBe("TBODY");
  fireEvent.click(await screen.findByRole("button", { name: "طرف‌حساب جدید" }));
  expect(screen.getByRole("dialog", { name: "طرف‌حساب جدید" })).toBeVisible();
  expect(screen.queryByRole("textbox", { name: "کد طرف‌حساب" })).not.toBeInTheDocument();
  fireEvent.change(screen.getByRole("textbox", { name: /^نام$/ }), {
    target: { value: "مشتری جدید" },
  });
  expect(screen.getByRole("button", { name: /^ذخیره$/ })).toBeDisabled();
  expect(screen.getByRole("textbox", { name: "کد ملی" })).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "کد اقتصادی (اختیاری)" })).not.toBeRequired();
  fireEvent.keyDown(screen.getByRole("combobox", { name: /نوع شخصیت/ }), { key: "Enter" });
  expect(screen.getAllByRole("option").map((option) => option.textContent)).toEqual([
    "حقیقی", "حقوقی", "مشارکت",
  ]);
  fireEvent.click(screen.getByRole("option", { name: "مشارکت" }));
  expect(screen.getByRole("textbox", { name: "شناسه اقتصادی" })).toBeRequired();
  expect(screen.queryByRole("textbox", { name: "شناسه ملی" })).not.toBeInTheDocument();
  fireEvent.keyDown(screen.getByRole("combobox", { name: /نوع شخصیت/ }), { key: "Enter" });
  fireEvent.click(screen.getByRole("option", { name: "حقوقی" }));
  expect(screen.getByRole("textbox", { name: /^نام شرکت$/ })).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "شناسه ملی" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("checkbox", { name: "مشتری" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "کارمند" }));
  fireEvent.click(screen.getByRole("button", { name: /مرحلهٔ بعد/ }));
  fireEvent.click(await screen.findByRole("button", { name: /^ذخیره$/ }));
  await waitFor(() => expect(api).toHaveBeenCalledWith(
    "/companies/c1/commercial/counterparties",
    expect.objectContaining({
      method: "POST",
      body: expect.objectContaining({
        name: "مشتری جدید", entity_kind: "legal_entity", roles: ["customer", "employee"],
      }),
    }),
  ));
  const creation = vi.mocked(api).mock.calls.find(([, options]) => options?.method === "POST");
  expect(creation?.[1]?.body).not.toHaveProperty("code");
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("renders an empty proforma list and supports adding and removing lines with optional description", async () => {
  pathname = "/commercial/proformas";
  render(<ProformasView />);
  const empty = await screen.findByText("پیش‌فاکتوری ثبت نشده است");
  expect(empty.closest("tr")?.parentElement?.tagName).toBe("TBODY");
  expect(await screen.findByRole("link", { name: "پیش‌فاکتور جدید" })).toHaveAttribute("href", "/commercial/proformas/new");
  pathname = "/commercial/proformas/new";
  render(<ProformaCreateView />);
  fireEvent.click(await screen.findByRole("button", { name: "افزودن ردیف" }));
  expect(screen.getByRole("group", { name: "ردیف ۲" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "حذف ردیف ۲" }));
  expect(screen.queryByRole("group", { name: "ردیف ۲" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "مرحلهٔ بعد" })).toBeDisabled();
});

it("supports percent and fixed discounts and discount templates on both proforma lines and total invoice", async () => {
  pathname = "/commercial/proformas/new";
  vi.mocked(api).mockImplementation(async (path, options) => {
    if (path.endsWith("capabilities")) return { can_manage_accounts: true, can_prepare: true };
    if (path.includes("commercial/counterparties")) {
      return { items: [{ id: "p1", code: "C-1", name: "مشتری الف", version: 1 }], total: 1 };
    }
    if (path.includes("commercial/discount-templates")) {
      return {
        items: [
          {
            id: "dt-pct",
            company_id: "c1",
            version: 1,
            title: "تخفیف وفاداری",
            scope: "sale",
            calc_type: "percent",
            rate_pct: "10",
            amount_irr: "0",
            account_id: null,
            active: true,
            description: "",
          },
          {
            id: "dt-fix",
            company_id: "c1",
            version: 1,
            title: "تخفیف نقدی",
            scope: "sale",
            calc_type: "fixed",
            rate_pct: "0",
            amount_irr: "5000",
            account_id: null,
            active: true,
            description: "",
          },
        ],
        total: 2,
      };
    }
    if (path.endsWith("commercial/proformas") && options?.method === "POST") {
      return { id: "pf-1", number: "PF-1", version: 1 };
    }
    return { items: [], total: 0 };
  });

  render(<ProformaCreateView />);

  // Select counterparty
  const partyCombo = await screen.findByRole("combobox", { name: /طرف‌حساب/ });
  fireEvent.click(partyCombo);
  fireEvent.click(await screen.findByRole("option", { name: "مشتری الف · C-1" }));

  // Set quantity = 2, unit_price = 100000
  fireEvent.change(screen.getByRole("textbox", { name: /تعداد/ }), { target: { value: "2" } });
  fireEvent.change(screen.getByRole("textbox", { name: /بهای واحد/ }), { target: { value: "100000" } });

  // Apply 10% discount template on the line
  const lineTplCombo = await screen.findByRole("combobox", { name: "الگوی تخفیف ردیف" });
  fireEvent.keyDown(lineTplCombo, { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: /تخفیف وفاداری/ }));
  expect(screen.getByRole("textbox", { name: /درصد تخفیف ردیف/ })).toHaveValue("10");
  expect(screen.getByText(/مبلغ تخفیف ردیف:/)).toHaveTextContent("۲۰٬۰۰۰ ریال");

  // Update quantity to 3 -> line percent discount recalculates to 30,000
  fireEvent.change(screen.getByRole("textbox", { name: /تعداد/ }), { target: { value: "3" } });
  expect(screen.getByText(/مبلغ تخفیف ردیف:/)).toHaveTextContent("۳۰٬۰۰۰ ریال");

  // Go to step 2
  fireEvent.click(screen.getByRole("button", { name: "مرحلهٔ بعد" }));
  expect(await screen.findByRole("combobox", { name: "نوع تخفیف کل" })).toBeVisible();

  // Apply fixed discount template on invoice, then switch to manual percent (5%)
  const invTplCombo = screen.getByRole("combobox", { name: "اعمال از الگوی تخفیف" });
  fireEvent.keyDown(invTplCombo, { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: /تخفیف نقدی/ }));
  expect(screen.getByRole("textbox", { name: /تخفیف کل پیش‌فاکتور/ })).toHaveValue("۵٬۰۰۰");

  // Switch invoice discount type to percent and enter 5%
  fireEvent.keyDown(screen.getByRole("combobox", { name: "نوع تخفیف کل" }), { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: "درصدی (٪)" }));
  fireEvent.change(screen.getByRole("textbox", { name: /درصد تخفیف کل/ }), { target: { value: "5" } });
  // Line subtotal = 300,000 - 30,000 = 270,000; 5% = 13,500
  expect(screen.getByText(/مبلغ محاسبه‌شده:/)).toHaveTextContent("۱۳٬۵۰۰ ریال");

  // Submit proforma
  fireEvent.click(screen.getByRole("button", { name: "صدور پیش‌فاکتور" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "/companies/c1/commercial/proformas",
      expect.objectContaining({
        method: "POST",
        body: expect.objectContaining({
          invoice_discount: "13500",
          lines: [
            expect.objectContaining({
              quantity: 3,
              unit_price: "100000",
              discount: "30000",
            }),
          ],
        }),
      }),
    ),
  );
});

it("defaults sales invoice line VAT from item is_vat_subject and allows manual editing", async () => {
  pathname = "/receivables/new";
  vi.mocked(api).mockImplementation(async (path) => {
    if (path.endsWith("capabilities")) return { can_manage_accounts: true, can_prepare: true };
    if (path.includes("accounting/inventory")) {
      return {
        items: [
          { id: "it-vat", name: "کالای مشمول", code: "1", base_unit: "عدد", item_kind: "goods", is_vat_subject: true, active: true, version: 1 },
          { id: "it-free", name: "کالای معاف", code: "2", base_unit: "عدد", item_kind: "goods", is_vat_subject: false, active: true, version: 1 },
        ],
        warehouses: [{ id: "wh1", name: "انبار اصلی", code: "1", active: true, version: 1 }],
        balances: [],
        movements: [],
      };
    }
    return { items: [], total: 0 };
  });

  render(<SalesInvoiceCreateView />);
  const itemCombo = await screen.findByRole("combobox", { name: /کالای ردیف ۱/ });
  fireEvent.keyDown(itemCombo, { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: /کالای مشمول/ }));

  const vatInput = screen.getByRole("textbox", { name: /ارزش افزوده/ });
  expect(vatInput).toHaveValue("10");

  // Switch to non-VAT item -> defaults to 0
  fireEvent.keyDown(itemCombo, { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: /کالای معاف/ }));
  expect(vatInput).toHaveValue("0");

  // User can still edit VAT percentage manually
  fireEvent.change(vatInput, { target: { value: "5" } });
  expect(vatInput).toHaveValue("5");
});
