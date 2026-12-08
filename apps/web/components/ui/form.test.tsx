import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useForm } from "react-hook-form";
import { describe, expect, it, vi } from "vitest";
import { Button } from "./button";
import { Checkbox } from "./checkbox";
import { Field } from "./field";
import { Form } from "./form";
import { Input, Textarea } from "./input";
import { Switch } from "./switch";
describe("accessible form validation", () => {
  it("blocks whitespace values and focuses the field associated with its error", () => {
    const submit = vi.fn((event) => event.preventDefault());
    render(
      <Form onSubmit={submit}>
        <Field id="name" label="نام">
          <Input id="name" required defaultValue="   " />
        </Field>
        <Button type="submit">ذخیره</Button>
      </Form>,
    );
    fireEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    const input = screen.getByLabelText("نام");
    expect(submit).not.toHaveBeenCalled();
    expect(input).toHaveFocus();
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription("این مورد را وارد کنید.");
    fireEvent.input(input, { target: { value: "نام شرکت" } });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    expect(submit).toHaveBeenCalledTimes(1);
  });
});
it("associates server field errors and removes corrected errors", () => {
  render(
    <Form fieldErrors={{ email: "این ایمیل قابل استفاده نیست." }}>
      <Field id="account-email" label="ایمیل">
        <Input id="account-email" defaultValue="old@example.test" />
      </Field>
    </Form>,
  );
  const input = screen.getByLabelText("ایمیل");
  expect(input).toHaveAttribute("aria-invalid", "true");
  expect(input).toHaveAccessibleDescription(
    "این ایمیل قابل استفاده نیست.",
  );
  fireEvent.input(input, { target: { value: "new@example.test" } });
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(input).not.toHaveAttribute("aria-describedby");
});

describe("keyboard navigation in Form", () => {
  it("navigates between inputs, checkbox, switch, and submit button with arrow keys in RTL", () => {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    render(
      <Form dir="rtl">
        <Field id="f-title" label="عنوان">
          <Input id="f-title" defaultValue="" />
        </Field>
        <Field id="f-code" label="کد">
          <Input id="f-code" defaultValue="" />
        </Field>
        <Checkbox id="f-active" label="فعال" checked={false} onCheckedChange={() => {}} />
        <Switch label="تایید خودکار" checked={false} onCheckedChange={() => {}} />
        <Button type="submit">ذخیره</Button>
      </Form>,
    );

    const title = screen.getByLabelText("عنوان");
    const code = screen.getByLabelText("کد");
    const active = screen.getByRole("checkbox", { name: "فعال" });
    const autoApprove = screen.getByRole("switch", { name: "تایید خودکار" });
    const submit = screen.getByRole("button", { name: "ذخیره" });

    title.focus();
    expect(title).toHaveFocus();

    fireEvent.keyDown(title, { key: "ArrowDown" });
    expect(code).toHaveFocus();

    fireEvent.keyDown(code, { key: "ArrowLeft" });
    expect(active).toHaveFocus();

    fireEvent.keyDown(active, { key: "ArrowDown" });
    expect(autoApprove).toHaveFocus();

    fireEvent.keyDown(autoApprove, { key: "ArrowDown" });
    expect(submit).toHaveFocus();

    fireEvent.keyDown(submit, { key: "ArrowUp" });
    expect(autoApprove).toHaveFocus();

    fireEvent.keyDown(autoApprove, { key: "ArrowRight" });
    expect(active).toHaveFocus();
  });

  it("keeps ArrowLeft/ArrowRight inside text input until cursor reaches edge", () => {
    render(
      <Form dir="rtl">
        <Field id="f-first" label="اول">
          <Input id="f-first" defaultValue="سلام" />
        </Field>
        <Field id="f-second" label="دوم">
          <Input id="f-second" defaultValue="" />
        </Field>
      </Form>,
    );

    const first = screen.getByLabelText("اول") as HTMLInputElement;
    const second = screen.getByLabelText("دوم");

    first.focus();
    first.setSelectionRange(2, 2);
    fireEvent.keyDown(first, { key: "ArrowLeft" });
    expect(first).toHaveFocus();

    first.setSelectionRange(4, 4);
    fireEvent.keyDown(first, { key: "ArrowLeft" });
    expect(second).toHaveFocus();
  });

  it("uses 2D spatial navigation for ArrowDown/ArrowUp in multi-column grids", () => {
    render(
      <Form dir="rtl">
        <Field id="g-1" label="ستون راست ردیف ۱">
          <Input id="g-1" defaultValue="" />
        </Field>
        <Field id="g-2" label="ستون چپ ردیف ۱">
          <Input id="g-2" defaultValue="" />
        </Field>
        <Field id="g-3" label="ستون راست ردیف ۲">
          <Input id="g-3" defaultValue="" />
        </Field>
        <Field id="g-4" label="ستون چپ ردیف ۲">
          <Input id="g-4" defaultValue="" />
        </Field>
      </Form>,
    );

    const g1 = screen.getByLabelText("ستون راست ردیف ۱");
    const g2 = screen.getByLabelText("ستون چپ ردیف ۱");
    const g3 = screen.getByLabelText("ستون راست ردیف ۲");
    const g4 = screen.getByLabelText("ستون چپ ردیف ۲");

    const rect = (left: number, top: number): DOMRect =>
      ({ left, top, right: left + 100, bottom: top + 40, width: 100, height: 40, x: left, y: top, toJSON: () => ({}) }) as DOMRect;

    vi.spyOn(g1, "getBoundingClientRect").mockReturnValue(rect(200, 100));
    vi.spyOn(g2, "getBoundingClientRect").mockReturnValue(rect(50, 100));
    vi.spyOn(g3, "getBoundingClientRect").mockReturnValue(rect(200, 180));
    vi.spyOn(g4, "getBoundingClientRect").mockReturnValue(rect(50, 180));

    g1.focus();
    fireEvent.keyDown(g1, { key: "ArrowDown" });
    expect(g3).toHaveFocus();

    fireEvent.keyDown(g3, { key: "ArrowLeft" });
    expect(g4).toHaveFocus();

    fireEvent.keyDown(g4, { key: "ArrowUp" });
    expect(g2).toHaveFocus();
  });

  it("submits the form on Ctrl+Enter and Cmd+Enter", () => {
    const submit = vi.fn((event) => event.preventDefault());
    render(
      <Form onSubmit={submit}>
        <Field id="note" label="توضیحات">
          <Textarea id="note" defaultValue="متن" />
        </Field>
        <Button type="submit">ثبت</Button>
      </Form>,
    );

    const textarea = screen.getByLabelText("توضیحات");
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });
    fireEvent.keyDown(textarea, { key: "Enter", metaKey: true });
    expect(submit).toHaveBeenCalledTimes(2);
  });

  it("integrates with react-hook-form methods and displays Field errors", async () => {
    const onValid = vi.fn();
    function RhfSample() {
      const methods = useForm({ defaultValues: { title: "" } });
      return (
        <Form methods={methods} onSubmit={methods.handleSubmit(onValid)}>
          <Field id="rhf-title" name="title" label="عنوان الگو" required>
            <Input
              id="rhf-title"
              {...methods.register("title", { required: "عنوان الزامی است." })}
            />
          </Field>
          <Button type="submit">ذخیره</Button>
        </Form>
      );
    }

    render(<RhfSample />);
    fireEvent.click(screen.getByRole("button", { name: "ذخیره" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("عنوان الزامی است.");
    });
    expect(onValid).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("عنوان الگو"), {
      target: { value: "الگوی نمونه" },
    });
    fireEvent.click(screen.getByRole("button", { name: "ذخیره" }));

    await waitFor(() => {
      expect(onValid).toHaveBeenCalledWith(
        { title: "الگوی نمونه" },
        expect.anything(),
      );
    });
  });
});
