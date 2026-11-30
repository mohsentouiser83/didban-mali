import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StocktakingView } from "./stocktaking-view";

const mockRequest = vi.fn();

vi.mock("@/hooks/workspace", () => ({
  useWorkspace: () => ({
    user: { id: "user-1" },
    company: { id: "comp-1", name: "شرکت نمونه", module_access: {} },
    periodId: "period-1",
    periods: [{ id: "period-1", name: "۱۴۰۵" }],
    companyPath: (path: string) => `/companies/comp-1/${path}`,
    refresh: vi.fn(),
  }),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: (...args: unknown[]) => mockRequest(...args),
    apiCommand: (...args: unknown[]) => mockRequest(...args),
  };
});

describe("StocktakingView", () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn();
    mockRequest.mockReset();
    mockRequest.mockImplementation(async (url: string, init?: { method?: string }) => {
      if (url.includes("/stocktaking/options")) {
        return {
          can_create: true,
          warehouses: [{ value: "wh-1", label: "انبار مرکزی" }],
        };
      }
      if (url.includes("/stocktaking/sheet")) {
        return {
          warehouse_id: "wh-1",
          warehouse_name: "انبار مرکزی",
          as_of: "2026-09-05",
          items: [
            {
              item_id: "item-1",
              item_code: "1001",
              item_name: "کالای اول",
              base_unit: "عدد",
              system_quantity: 10,
              latest_movement_date: "2026-09-01",
            },
          ],
        };
      }
      if (url.includes("/stocktaking") && init?.method === "POST") {
        return { id: "op-1", draft: { id: "draft-1" } };
      }
      return { items: [], next_cursor: null };
    });
  });

  it("renders empty state, opens count sheet drawer, computes shortage badge, and submits draft", async () => {
    render(<StocktakingView />);
    expect(await screen.findByText("هنوز سندی برای انبارگردانی ثبت نشده است.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "انبارگردانی جدید" }));
    expect(await screen.findByText("کالای اول")).toBeInTheDocument();
    expect(screen.getByText("تطابق")).toBeInTheDocument();

    const countInput = screen.getByLabelText("شمارش فیزیکی کالای اول");
    fireEvent.change(countInput, { target: { value: "7" } });
    expect(screen.getByText("کسری ۳")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "ثبت انبارگردانی" }));

    await waitFor(() => {
      const postCall = mockRequest.mock.calls.find(
        ([url, init]) => String(url).endsWith("/stocktaking") && (init as { method?: string })?.method === "POST",
      );
      expect(postCall).toBeTruthy();
    });
  });
});
