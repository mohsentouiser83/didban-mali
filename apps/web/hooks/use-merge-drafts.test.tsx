import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import type { JournalDraft } from "@/lib/accounting";
import { useMergeDrafts } from "./use-merge-drafts";

const workspace = vi.hoisted(() => ({
  company: { id: "company-a", role: "owner" },
  periodId: "period-a",
  companyPath: (resource: string) => `/companies/${workspace.company.id}/${resource}`,
}));

vi.mock("./workspace", () => ({ useWorkspace: () => workspace }));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()),
  api: vi.fn(),
}));
vi.mock("@/components/ui/sonner", () => ({ notify: { success: vi.fn() } }));

const drafts: JournalDraft[] = [
  {
    id: "d1",
    version: 2,
    period_id: "period-a",
    date: "2026-11-01",
    description: "سند اول",
    reference_number: "1",
    document_number: "DOC-1",
    original_unit: "IRR",
    state: "draft",
    lines: [
      { account_id: "a", party_id: "", debit: "100", credit: "0" },
      { account_id: "b", party_id: "", debit: "0", credit: "100" },
    ],
  },
  {
    id: "d2",
    version: 3,
    period_id: "period-a",
    date: "2026-11-05",
    description: "سند دوم",
    reference_number: "2",
    document_number: "DOC-2",
    original_unit: "IRR",
    state: "draft",
    lines: [
      { account_id: "a", party_id: "", debit: "200", credit: "0" },
      { account_id: "b", party_id: "", debit: "0", credit: "200" },
    ],
  },
];

beforeEach(() => {
  vi.mocked(api).mockReset();
  vi.mocked(api).mockImplementation(async (path) => {
    if (path.endsWith("next-numbers")) {
      return { reference_number: "10", document_number: "DOC-10" };
    }
    return { id: "merged-1" };
  });
});

it("prefills latest date and document number, validates description, and posts merge payload", async () => {
  const onMerged = vi.fn();
  const { result } = renderHook(() => useMergeDrafts(onMerged));

  act(() => result.current.openDialog(drafts));
  expect(result.current.open).toBe(true);
  expect(result.current.date).toBe("2026-11-05");
  await waitFor(() => expect(result.current.documentNumber).toBe("DOC-10"));

  act(() => result.current.setDescription("   "));
  act(() => result.current.submit(drafts));
  expect(result.current.errors["merge-description"]).toBeTruthy();

  act(() => result.current.setDescription("سند تجمیعی آبان"));
  act(() => result.current.submit(drafts));

  await waitFor(() => expect(onMerged).toHaveBeenCalledOnce());
  expect(vi.mocked(api)).toHaveBeenCalledWith(
    "/companies/company-a/accounting/drafts/merge",
    expect.objectContaining({
      method: "POST",
      body: {
        items: [
          { draft_id: "d1", expected_version: 2 },
          { draft_id: "d2", expected_version: 3 },
        ],
        period_id: "period-a",
        date: "2026-11-05",
        description: "سند تجمیعی آبان",
        document_number: "DOC-10",
      },
    }),
  );
  expect(result.current.open).toBe(false);
});
