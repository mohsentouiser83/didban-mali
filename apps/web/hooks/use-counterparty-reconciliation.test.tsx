import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import {
  parseStatementText,
  useCounterpartyReconciliation,
  validateStatementRow,
} from "./use-counterparty-reconciliation";

const workspace = vi.hoisted(() => ({
  company: { id: "company-a" },
  canWrite: true,
  unit: "IRR" as const,
  companyPath: (resource: string) => `/companies/${workspace.company.id}/${resource}`,
}));

vi.mock("./workspace", () => ({ useWorkspace: () => workspace }));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()),
  api: vi.fn(),
}));

beforeEach(() => {
  workspace.company = { id: "company-a" };
  workspace.canWrite = true;
  vi.mocked(api).mockReset();
  vi.mocked(api).mockResolvedValue({
    items: [
      {
        id: "cp-1",
        code: "CUST-001",
        name: "مشتری نمونه",
        transaction_count: 5,
        debit_total: "1000000",
        credit_total: "400000",
        current_balance: "600000",
        direction: "debtor",
      },
    ],
  });
});

it("loads candidates and handles statement parsing and row management", async () => {
  const { result } = renderHook(() => useCounterpartyReconciliation());

  await waitFor(() => expect(result.current.candidates.loading).toBe(false));
  expect(result.current.candidates.data?.items).toHaveLength(1);

  act(() => result.current.setSelectedPartyId("cp-1"));
  expect(result.current.selectedPartyId).toBe("cp-1");

  act(() => {
    result.current.parsePastedTable(
      "1403/05/10\tINV-101\t1000000\t0\tفاکتور فروش\n1403/05/15\tPAY-201\t0\t400000\tحواله بانکی",
    );
  });
  expect(result.current.statementRows).toHaveLength(2);
  expect(result.current.statementRows[0].reference).toBe("INV-101");
  expect(result.current.statementRows[0].debit).toBe("1000000");
  expect(result.current.statementRows[0].description).toBe("فاکتور فروش");
  expect(result.current.statementRows[1].credit).toBe("400000");

  act(() => {
    result.current.addManualRow({ date: "1403/05/20", reference: "INV-103", debit: "500000", credit: "0", description: "" });
  });
  expect(result.current.statementRows).toHaveLength(3);
  act(() => result.current.removeRow(2));
  expect(result.current.statementRows).toHaveLength(2);
  act(() => result.current.clearRows());
  expect(result.current.statementRows).toHaveLength(0);
});

it("keeps thousands separators inside amounts and skips header rows", () => {
  const rows = parseStatementText(
    "تاریخ\tشماره\tبدهکار\tبستانکار\tشرح\n۱۴۰۳/۰۲/۱۰\tINV-1\t100,000,000\t0\tفروش\n1403/02/11\tPAY-1\t0\t۲۵٬۰۰۰\tدریافت",
  );
  expect(rows).toHaveLength(2);
  expect(rows[0]).toMatchObject({ date: "1403/02/10", debit: "100000000", credit: "0", description: "فروش" });
  expect(rows[1]).toMatchObject({ debit: "0", credit: "25000" });
});

it("reads a four-column paste as a signed amount with description", () => {
  const rows = parseStatementText("1403/02/10\tINV-1\t-5000\tبرگشت از فروش");
  expect(rows[0]).toMatchObject({ debit: "0", credit: "5000", description: "برگشت از فروش" });
});

it("validates statement rows", () => {
  const base = { date: "1403/02/10", reference: "", description: "" };
  expect(validateStatementRow({ ...base, debit: "100", credit: "0" })).toBeNull();
  expect(validateStatementRow({ ...base, debit: "100", credit: "5" })).not.toBeNull();
  expect(validateStatementRow({ ...base, debit: "0", credit: "0" })).not.toBeNull();
  expect(validateStatementRow({ ...base, date: "10/02", debit: "1", credit: "0" })).not.toBeNull();
});

it("clears rows and previous results when the counterparty changes", async () => {
  const { result } = renderHook(() => useCounterpartyReconciliation("cp-1"));
  await waitFor(() => expect(result.current.candidates.loading).toBe(false));
  act(() => {
    result.current.parsePastedTable("1403/02/10\tINV-1\t100\t0");
  });
  expect(result.current.statementRows).toHaveLength(1);
  act(() => result.current.setSelectedPartyId("cp-2"));
  expect(result.current.statementRows).toHaveLength(0);
  expect(result.current.activeRun).toBeNull();
});

it("opens a history run through the details API", async () => {
  const { result } = renderHook(() => useCounterpartyReconciliation("cp-1"));
  await waitFor(() => expect(result.current.candidates.loading).toBe(false));
  vi.mocked(api).mockResolvedValueOnce({ id: "run-1", status: "open", payload: { summary: {} } });
  await act(async () => {
    await result.current.openRun("run-1");
  });
  expect(vi.mocked(api)).toHaveBeenCalledWith("/companies/company-a/counterparties/reconciliations/run-1");
  expect(result.current.activeRun?.id).toBe("run-1");
});
