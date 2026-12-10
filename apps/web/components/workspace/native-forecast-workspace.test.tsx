import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { NativeForecastWorkspace } from "./native-forecast-workspace";

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

const mockCreate = vi.fn();
const state = vi.hoisted(() => ({
  canWrite: true,
  busy: false,
}));

vi.mock("@/hooks/use-native-forecasts", () => ({
  useNativeForecasts: () => ({
    workspace: {
      company: { id: "c1", name: "شرکت نمونه" },
      unit: "IRR",
      canWrite: state.canWrite,
    },
    command: { busy: state.busy, error: null },
    statements: {
      loading: false,
      error: null,
      data: {
        items: [{ id: "stmt-12345678", snapshot: { as_of: "2026-08-31" } }],
      },
      hasPrevious: false,
      hasNext: false,
      previous: vi.fn(),
      next: vi.fn(),
    },
    plans: {
      loading: false,
      error: null,
      data: { items: [] },
      hasPrevious: false,
      hasNext: false,
      previous: vi.fn(),
      next: vi.fn(),
    },
    statementId: "stmt-12345678",
    setStatementId: vi.fn(),
    complete: false,
    setComplete: vi.fn(),
    plan: null,
    run: null,
    forecast: null,
    question: undefined,
    dialogOpen: false,
    setDialogOpen: vi.fn(),
    date: "",
    setDate: vi.fn(),
    unknown: false,
    setUnknown: vi.fn(),
    choice: "",
    setChoice: vi.fn(),
    canAnswer: false,
    answer: vi.fn(),
    create: mockCreate,
    load: vi.fn(),
    actualId: "",
    setActualId: vi.fn(),
    evaluation: { data: undefined, loading: false, error: null },
    events: [],
    eventPage: 0,
    eventTotal: 0,
    previousEvents: vi.fn(),
    nextEvents: vi.fn(),
    exportHref: null,
    sourceHref: null,
  }),
}));

describe("NativeForecastWorkspace", () => {
  beforeEach(() => {
    state.canWrite = true;
    state.busy = false;
    mockCreate.mockReset();
  });

  it("keeps forecast creation inside a drawer until opened", () => {
    render(<NativeForecastWorkspace />);

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "ساخت پیش‌بینی ۳۰روزه" }));

    const dialog = screen.getByRole("dialog", { name: "ساخت پیش‌بینی ۳۰روزه" });
    expect(dialog).toBeVisible();
    expect(screen.getByRole("checkbox")).toBeVisible();

    const submitButtons = screen.getAllByRole("button", { name: "ساخت پیش‌بینی ۳۰روزه" });
    fireEvent.click(submitButtons[submitButtons.length - 1]);

    expect(mockCreate).toHaveBeenCalledTimes(1);
    const onCreated = mockCreate.mock.calls[0][0];
    expect(typeof onCreated).toBe("function");
  });

  it("hides the add button when user cannot write", () => {
    state.canWrite = false;
    render(<NativeForecastWorkspace />);

    expect(screen.queryByRole("button", { name: "ساخت پیش‌بینی ۳۰روزه" })).not.toBeInTheDocument();
  });
});
