import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SalesOverviewView } from "./sales-overview-view";

const sampleData = {
  period_id: null,
  date_from: null,
  date_to: null,
  settlement_type: null,
  payment_mode: null,
  counterparty_id: null,
  item_id: null,
  warehouse_id: null,
  summary: {
    invoice_count: 2,
    cash_invoice_count: 1,
    on_account_invoice_count: 1,
    mixed_invoice_count: 0,
    gross_sales_irr: "35000000",
    discount_total_irr: "0",
    additions_total_irr: "0",
    vat_total_irr: "0",
    net_sales_irr: "35000000",
    returns_total_irr: "0",
    effective_net_sales_irr: "35000000",
    cash_amount_irr: "20000000",
    non_cash_amount_irr: "15000000",
    cheque_amount_irr: "0",
    on_account_amount_irr: "15000000",
    applied_credit_irr: "0",
    cost_total_irr: "18000000",
    gross_profit_irr: "17000000",
  },
  by_settlement: [
    {
      settlement_type: "cash" as const,
      label: "نقدی",
      invoice_count: 1,
      net_amount_irr: "20000000",
      cash_amount_irr: "20000000",
      non_cash_amount_irr: "0",
      cheque_amount_irr: "0",
      on_account_amount_irr: "0",
      applied_credit_irr: "0",
      share_pct: "57.1",
    },
    {
      settlement_type: "on_account" as const,
      label: "نسیه",
      invoice_count: 1,
      net_amount_irr: "15000000",
      cash_amount_irr: "0",
      non_cash_amount_irr: "15000000",
      cheque_amount_irr: "0",
      on_account_amount_irr: "15000000",
      applied_credit_irr: "0",
      share_pct: "42.9",
    },
    {
      settlement_type: "mixed" as const,
      label: "ترکیبی",
      invoice_count: 0,
      net_amount_irr: "0",
      cash_amount_irr: "0",
      non_cash_amount_irr: "0",
      cheque_amount_irr: "0",
      on_account_amount_irr: "0",
      applied_credit_irr: "0",
      share_pct: "0",
    },
  ],
  by_item: [
    {
      key: "item:i1",
      item_id: "i1",
      item_code: "ITM-01",
      item_name: "لپ‌تاپ صنعتی",
      line_kind: "goods" as const,
      unit: "دستگاه",
      invoice_count: 2,
      quantity_sold: 3,
      quantity_returned: 0,
      net_quantity: 3,
      gross_amount_irr: "35000000",
      discount_irr: "0",
      vat_amount_irr: "0",
      net_amount_irr: "35000000",
      cost_irr: "18000000",
      gross_profit_irr: "17000000",
      share_pct: "100",
    },
  ],
  by_warehouse: [
    {
      key: "wh:w1",
      warehouse_id: "w1",
      warehouse_code: "WH-01",
      warehouse_name: "انبار مرکزی",
      invoice_count: 2,
      item_count: 1,
      quantity_sold: 3,
      quantity_returned: 0,
      net_quantity: 3,
      gross_amount_irr: "35000000",
      discount_irr: "0",
      vat_amount_irr: "0",
      net_amount_irr: "35000000",
      cost_irr: "18000000",
      gross_profit_irr: "17000000",
      share_pct: "100",
    },
  ],
  by_counterparty: [
    {
      counterparty_id: "cp1",
      counterparty_code: "C-01",
      counterparty_name: "فروشگاه بهار",
      invoice_count: 1,
      gross_amount_irr: "20000000",
      discount_irr: "0",
      vat_amount_irr: "0",
      net_amount_irr: "20000000",
      returns_total_irr: "0",
      cash_amount_irr: "20000000",
      non_cash_amount_irr: "0",
      cheque_amount_irr: "0",
      on_account_amount_irr: "0",
      open_balance_irr: "0",
      share_pct: "57.1",
    },
  ],
  by_date: [
    {
      date: "2026-04-01",
      invoice_count: 1,
      net_amount_irr: "20000000",
      cash_amount_irr: "20000000",
      non_cash_amount_irr: "0",
    },
  ],
  invoices: [
    {
      id: "d1",
      number: "SL-101",
      issue_date: "2026-04-01",
      due_date: null,
      counterparty_id: "cp1",
      counterparty_name: "فروشگاه بهار",
      settlement_type: "cash" as const,
      status: "posted",
      net_amount_irr: "20000000",
      cash_amount_irr: "20000000",
      non_cash_amount_irr: "0",
      cheque_amount_irr: "0",
      on_account_amount_irr: "0",
      applied_credit_irr: "0",
      returns_total_irr: "0",
      line_count: 1,
    },
  ],
};

const useResourceMock = vi.fn();

vi.mock("@/hooks/use-resource", () => ({
  useResource: (url: string) => useResourceMock(url),
}));

vi.mock("@/hooks/workspace", () => ({
  useWorkspace: () => ({
    company: { id: "c1", name: "شرکت نمونه" },
    user: { id: "u1" },
    unit: "IRR",
    periods: [{ id: "p1", name: "سال ۱۴۰۵" }],
  }),
}));

vi.mock("./page-parts", () => ({
  PageHeader: ({ title, action }: { title: string; action?: React.ReactNode }) => (
    <header>
      <h1>{title}</h1>
      {action}
    </header>
  ),
  Panel: ({ title, action, children }: { title?: string; action?: React.ReactNode; children: React.ReactNode }) => (
    <section>
      {title && <h2>{title}</h2>}
      {action}
      {children}
    </section>
  ),
  NoCompany: () => null,
}));

vi.mock("recharts", () => ({
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  BarChart: ({ children }: { children: React.ReactNode }) => <div data-testid="sales-chart">{children}</div>,
  CartesianGrid: () => null,
  XAxis: () => null,
  YAxis: () => null,
  Tooltip: () => null,
  Bar: () => null,
}));

describe("SalesOverviewView", () => {
  it("renders KPIs and switches between item, counterparty, settlement, and invoice tabs", () => {
    useResourceMock.mockReturnValue({ data: sampleData, loading: false, error: null });
    render(<SalesOverviewView />);

    expect(screen.getByRole("heading", { name: "مرور و تحلیل فروش" })).toBeInTheDocument();
    expect(screen.getByText("فروش خالص")).toBeInTheDocument();
    expect(screen.getByText("فروش نقدی")).toBeInTheDocument();
    expect(screen.getByText("فروش غیرنقدی")).toBeInTheDocument();

    // Default tab: items
    const table = screen.getByRole("table");
    expect(within(table).getByText("لپ‌تاپ صنعتی")).toBeInTheDocument();

    // Switch to counterparties tab
    fireEvent.click(screen.getByRole("tab", { name: /بر اساس طرف‌حساب/ }));
    expect(within(screen.getByRole("table")).getByText("فروشگاه بهار")).toBeInTheDocument();

    // Switch to warehouses tab
    fireEvent.click(screen.getByRole("tab", { name: /بر اساس انبار/ }));
    expect(within(screen.getByRole("table")).getByText("انبار مرکزی")).toBeInTheDocument();

    // Switch to settlement tab
    fireEvent.click(screen.getByRole("tab", { name: /نقدی و غیرنقدی/ }));
    expect(within(screen.getByRole("table")).getByText("نقدی")).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("نسیه")).toBeInTheDocument();

    // Switch to invoices tab
    fireEvent.click(screen.getByRole("tab", { name: /فهرست فاکتورها/ }));
    expect(within(screen.getByRole("table")).getByRole("link", { name: "SL-101" })).toHaveAttribute(
      "href",
      "/receivables?reference=SL-101",
    );
  });

  it("renders ناموجود when cost or gross profit is null", () => {
    useResourceMock.mockReturnValue({
      data: {
        ...sampleData,
        cost_available: false,
        limitations: ["missing_valid_goods_cost"],
        summary: {
          ...sampleData.summary,
          cost_total_irr: null,
          gross_profit_irr: null,
        },
        by_item: [{ ...sampleData.by_item[0], cost_irr: null, gross_profit_irr: null }],
        by_warehouse: [{ ...sampleData.by_warehouse[0], cost_irr: null, gross_profit_irr: null }],
      },
      loading: false,
      error: null,
    });
    render(<SalesOverviewView />);

    expect(screen.getByText(/بهای تمام‌شده: ناموجود/)).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getAllByText("ناموجود").length).toBeGreaterThanOrEqual(2);
  });
});
