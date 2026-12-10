import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MemberModuleFields } from "./member-module-fields";

describe("MemberModuleFields matrix", () => {
  it("shows every module with effective access and its source", () => {
    render(
      <MemberModuleFields
        value={{ treasury: { delete: true, edit: false }, reports: { view: false } }}
        role="viewer"
        disabled={false}
        businessMode="trading"
        onChange={vi.fn()}
        onPreset={vi.fn()}
      />,
    );
    expect(screen.getByRole("table", { name: "ماتریس دسترسی ماژولها و عملیات" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "خزانه و چک، حذف: مجاز (تنظیم اختصاصی)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "خزانه و چک، ویرایش: غیرمجاز (تنظیم اختصاصی)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "خزانه و چک، ایجاد: غیرمجاز (طبق نقش)" })).toBeInTheDocument();
    expect(screen.getByText("از منو پنهان میشود")).toBeInTheDocument();
    expect(screen.getByText("۳ تنظیم اختصاصی")).toBeInTheDocument();
  });

  it("hides inventory for service companies", () => {
    render(
      <MemberModuleFields value={{}} role="advisor" disabled={false} businessMode="service" onChange={vi.fn()} onPreset={vi.fn()} />,
    );
    expect(screen.queryByRole("rowheader", { name: /انبار/ })).not.toBeInTheDocument();
    expect(screen.getByText("همه طبق نقش")).toBeInTheDocument();
  });
});
