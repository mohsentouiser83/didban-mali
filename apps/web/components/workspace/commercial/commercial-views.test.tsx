import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { CounterpartiesView } from "./counterparties-view";
import { ProformaCreateView } from "./proforma-create-view";
import { ProformasView } from "./proformas-view";

let pathname = "/commercial/counterparties";
vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));
vi.mock("@/hooks/workspace", () => ({
  useWorkspace: () => ({
    company: { id: "c1" },
    companyPath: (resource: string) => `/companies/c1/${resource}`,
  }),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/api")>(),
  api: vi.fn(),
}));

beforeEach(() => {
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
