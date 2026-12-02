import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { SettlementCreateView } from "./settlement-create-view";
import { SettlementsView } from "./settlements-view";

let pathname = "/settlements";
const replace = vi.fn();

vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ push: vi.fn(), replace }),
}));

vi.mock("@/hooks/workspace", () => ({
  useWorkspace: () => ({
    user: { id: "u1" },
    company: {
      id: "c1",
      role: "owner",
      modules: { treasury: true, cashflow: true, commercial: true },
    },
    canWrite: true,
    periodId: "p1",
    unit: "IRR",
    companyPath: (resource: string) => `/companies/c1/${resource}`,
  }),
}));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/api")>(),
  api: vi.fn(),
}));

beforeEach(() => {
  replace.mockReset();
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  vi.mocked(api).mockReset();
  vi.mocked(api).mockImplementation(async (path, options) => {
    if (path.includes("commercial/counterparties")) {
      return { items: [{ id: "cp-1", name: "مشتری نمونه", code: "C-101" }] };
    }
    if (path.includes("treasury/accounts/options")) {
      return { items: [{ id: "ta-1", name: "بانک ملت", kind: "bank" }] };
    }
    if (path.includes("treasury/documents") && options?.body) {
      return { id: "td-new", number: "REC-099", version: 1, tools: [], allocations: [] };
    }
    return { items: [] };
  });
});

afterEach(() => vi.unstubAllGlobals());

it("links settlements page action to /settlements/new and completes the two-step wizard", async () => {
  pathname = "/settlements";
  const { unmount } = render(<SettlementsView />);
  expect(await screen.findByRole("link", { name: /ثبت دریافت یا پرداخت/ })).toHaveAttribute("href", "/settlements/new");
  unmount();

  pathname = "/settlements/new";
  render(<SettlementCreateView />);

  expect(screen.getByRole("heading", { name: "ثبت دریافت یا پرداخت" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "اطلاعات پایه سند" })).toBeInTheDocument();

  // Attempting to advance without selecting counterparty shows validation error
  fireEvent.click(screen.getByRole("button", { name: /مرحلهٔ بعد/ }));
  expect(await screen.findByText("طرف حساب را انتخاب کنید.")).toBeInTheDocument();

  // Select counterparty
  const partyCombo = await screen.findByRole("combobox", { name: /طرف حساب/ });
  fireEvent.keyDown(partyCombo, { key: "Enter" });
  fireEvent.click(await screen.findByRole("option", { name: "مشتری نمونه (C-101)" }));

  // Advance to step 2
  fireEvent.click(screen.getByRole("button", { name: /مرحلهٔ بعد/ }));
  expect(await screen.findByRole("heading", { name: "اقلام دریافت و پرداخت" })).toBeInTheDocument();

  // Fill tool amount and submit
  fireEvent.change(screen.getByLabelText(/مبلغ \(ریال\)/), { target: { value: "2500000" } });
  fireEvent.click(screen.getByRole("button", { name: "ثبت پیش‌نویس سند خزانه" }));

  await waitFor(() => {
    const postCall = vi.mocked(api).mock.calls.find(
      ([path, opts]) => path.includes("treasury/documents") && opts?.body,
    );
    expect(postCall).toBeDefined();
    expect(postCall![1]?.body).toMatchObject({
      direction: "receipt",
      period_id: "p1",
      party_id: "cp-1",
      unit: "IRR",
      tools: [expect.objectContaining({ tool_kind: "bank_transfer", amount: "2500000" })],
    });
    expect(replace).toHaveBeenCalledWith("/settlements");
  });
});
