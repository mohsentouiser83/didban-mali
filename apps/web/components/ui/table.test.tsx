import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
  TableRowHeader,
  DataTable,
  resolveImportedColumnIndex,
} from "./table";
import { ColumnFilteredTable } from "./column-filtered-table";
import * as tableExport from "./table-export";
import {
  TableImportArchiveContext,
  TableImportColumnMapperContext,
} from "@/hooks/table-import-archive";

describe("Table with stickyFirstColumn", () => {
  it("renders a standard table without sticky classes by default", () => {
    render(
      <Table data-testid="test-table">
        <TableHeader>
          <TableRow>
            <TableHead>عنوان</TableHead>
            <TableHead>مبلغ</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow>
            <TableCell>فاکتور ۱</TableCell>
            <TableCell>۱۰۰ ریال</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    );

    const table = screen.getByTestId("test-table");
    expect(table.className).not.toContain("[&_thead_th:first-child]:sticky");
    const cell = screen.getByText("فاکتور ۱");
    expect(cell.className).not.toContain("sticky start-0");
  });

  it("applies sticky first column utility classes when enabled on Table", () => {
    render(
      <Table stickyFirstColumn data-testid="sticky-table">
        <TableHeader>
          <TableRow>
            <TableHead>کد معین</TableHead>
            <TableHead>نام حساب</TableHead>
            <TableHead>گردش بدهکار</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow>
            <TableCell>۱۰۱۰</TableCell>
            <TableCell>صندوق مرکزی</TableCell>
            <TableCell>۵۰٬۰۰۰ ریال</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    );

    const table = screen.getByTestId("sticky-table");
    expect(table.className).toContain("[&_thead_th:first-child]:sticky");
    expect(table.className).toContain("[&_tbody_td:first-child]:sticky");
    expect(table.className).toContain("start-0");
    expect(table.className).toContain("bg-surface");
    expect(table.className).toContain("shadow-[1px_0_0_0_hsl(var(--border))]");
  });

  it("applies sticky classes when explicitly passed to TableHead, TableCell, or TableRowHeader", () => {
    render(
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead stickyFirstColumn data-testid="head-sticky">
              شناسه ردیف
            </TableHead>
            <TableHead>شرح</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow>
            <TableRowHeader stickyFirstColumn data-testid="rowhead-sticky">
              ردیف ۱
            </TableRowHeader>
            <TableCell stickyFirstColumn data-testid="cell-sticky">
              داده ردیف
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>
    );

    const head = screen.getByTestId("head-sticky");
    expect(head.className).toContain("sticky start-0 z-10 bg-surface shadow-[1px_0_0_0_hsl(var(--border))]");

    const rowHead = screen.getByTestId("rowhead-sticky");
    expect(rowHead.className).toContain("sticky start-0 z-10 bg-surface shadow-[1px_0_0_0_hsl(var(--border))]");

    const cell = screen.getByTestId("cell-sticky");
    expect(cell.className).toContain("sticky start-0 z-10 bg-surface shadow-[1px_0_0_0_hsl(var(--border))]");
  });
});

describe("Table Advanced Features (Sort, Pin, Filter, Export, Import, Fullscreen)", () => {
  const sampleTable = (
    <Table title="فهرست پرسنل">
      <TableHeader>
        <TableRow>
          <TableHead>نام پرسنل</TableHead>
          <TableHead numeric>حقوق پایه</TableHead>
          <TableHead>وضعیت</TableHead>
          <TableHead>عملیات</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        <TableRow data-testid="row-1">
          <TableCell>رضا احمدی</TableCell>
          <TableCell numeric>۵۰٬۰۰۰ ریال</TableCell>
          <TableCell>فعال</TableCell>
          <TableCell><button type="button">ویرایش</button></TableCell>
        </TableRow>
        <TableRow data-testid="row-2">
          <TableCell>علی موسوی</TableCell>
          <TableCell numeric>۳۰٬۰۰۰ ریال</TableCell>
          <TableCell>غیرفعال</TableCell>
          <TableCell><button type="button">ویرایش</button></TableCell>
        </TableRow>
        <TableRow data-testid="row-3">
          <TableCell>مریم کریمی</TableCell>
          <TableCell numeric>۸۰٬۰۰۰ ریال</TableCell>
          <TableCell>فعال</TableCell>
          <TableCell><button type="button">ویرایش</button></TableCell>
        </TableRow>
      </TableBody>
    </Table>
  );

  it("shows column filters and export controls on a read-only table", () => {
    render(sampleTable);

    expect(screen.queryByPlaceholderText("جست‌وجو در جدول")).not.toBeInTheDocument();
    expect(screen.getByLabelText("فیلتر ستون وضعیت")).toBeInTheDocument();
    expect(screen.getByLabelText("نمایش تمام صفحه")).toBeInTheDocument();
    expect(screen.getByLabelText("دانلود خروجی اکسل و PDF")).toBeInTheDocument();
    expect(screen.queryByLabelText("ورود اطلاعات از اکسل")).not.toBeInTheDocument();

    // Show/hide columns and reset button are removed
    expect(screen.queryByLabelText("مدیریت ستون‌ها")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("بازنشانی فیلترها")).not.toBeInTheDocument();
  });

  it("toggles sorting when sort button on column header is clicked", () => {
    render(sampleTable);

    const sortButtons = screen.getAllByLabelText("مرتب‌سازی ستون");
    expect(sortButtons.length).toBeGreaterThan(0);

    // Click sort on numeric column (index 1: حقوق پایه)
    const numericSortBtn = sortButtons[1];
    fireEvent.click(numericSortBtn);

    // Sorted ascending: row-2 (30k), row-1 (50k), row-3 (80k)
    const rows = screen.getAllByRole("row").slice(1); // skip header row
    expect(rows[0]).toHaveAttribute("data-testid", "row-2");
    expect(rows[1]).toHaveAttribute("data-testid", "row-1");
    expect(rows[2]).toHaveAttribute("data-testid", "row-3");

    // Click again: sort descending (80k, 50k, 30k)
    fireEvent.click(numericSortBtn);
    const descRows = screen.getAllByRole("row").slice(1);
    expect(descRows[0]).toHaveAttribute("data-testid", "row-3");
    expect(descRows[1]).toHaveAttribute("data-testid", "row-1");
    expect(descRows[2]).toHaveAttribute("data-testid", "row-2");
  });

  it("toggles pinning on column when pin button is clicked", () => {
    render(sampleTable);

    const pinButtons = screen.getAllByLabelText("پین ستون");
    expect(pinButtons.length).toBe(3);

    // Pin first column
    fireEvent.click(pinButtons[0]);

    const ths = screen.getAllByRole("columnheader");
    expect(ths[0].className).toContain("sticky");
    expect(ths[0].className).toContain("z-20");

    // Unpin first column
    fireEvent.click(pinButtons[0]);
    expect(ths[0].className).not.toContain("sticky z-20");
  });

  it("hides sort, pin, and filter controls on 'عملیات' column", () => {
    render(sampleTable);

    const opTh = screen.getByRole("columnheader", { name: /عملیات/i });
    expect(opTh).toBeInTheDocument();

    expect(opTh.querySelector("button[aria-label='پین ستون']")).toBeNull();
    expect(opTh.querySelector("button[aria-label='مرتب‌سازی ستون']")).toBeNull();
    expect(opTh.querySelector("button[aria-label*='فیلتر']")).toBeNull();
  });

  it("toggles fullscreen mode and exits via Escape key", () => {
    render(sampleTable);

    const fullscreenBtn = screen.getByLabelText("نمایش تمام صفحه");
    fireEvent.click(fullscreenBtn);

    // In fullscreen
    expect(screen.getByText("خروج از تمام صفحه (Esc)")).toBeInTheDocument();

    // Escape key press
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByText("خروج از تمام صفحه (Esc)")).toBeNull();
  });

  it("opens Excel import dialog and parses text data", async () => {
    const handleImport = vi.fn();
    render(
      <Table onImport={handleImport} title="فهرست پرسنل">
        <TableHeader>
          <TableRow>
            <TableHead>نام</TableHead>
            <TableHead>کد</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow>
            <TableCell>کاربر ۱</TableCell>
            <TableCell>۱۰۱</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    );

    const importBtn = screen.getByLabelText("ورود اطلاعات از اکسل");
    fireEvent.click(importBtn);

    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveClass("top-1/2", "-translate-y-1/2");
    expect(screen.queryByRole("button", { name: "چسباندن از اکسل" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "انصراف" })).not.toBeInTheDocument();

    const file = new File(["\uFEFFکد,نام\n105,رضا محمدی\n106,سارا راد"], "accounts.csv", { type: "text/csv" });
    const chooser = dialog.querySelector("input[type=file]")!;
    fireEvent.change(chooser, { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByText(/پیش‌نمایش داده‌های خوانده‌شده/)).toBeInTheDocument();
    });

    const confirmBtn = screen.getByText("تأیید و ورود به جدول");
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(handleImport).toHaveBeenCalledTimes(1);
    });
    expect(handleImport).toHaveBeenCalledWith(
      expect.objectContaining({
        headers: ["کد", "نام"],
        totalRows: 2,
      })
    );
  });

  it("triggers Excel and PDF export when requested", async () => {
    const excelSpy = vi.spyOn(tableExport, "exportTableToExcel").mockReturnValue(true);
    const pdfSpy = vi.spyOn(tableExport, "exportTableToPdf").mockReturnValue(true);

    render(sampleTable);

    const downloadBtn = screen.getByLabelText("دانلود خروجی اکسل و PDF");
    fireEvent.pointerDown(downloadBtn);

    const excelItem = await screen.findByText(/خروجی اکسل/);
    fireEvent.click(excelItem);
    expect(excelSpy).toHaveBeenCalledTimes(1);

    fireEvent.pointerDown(downloadBtn);
    const pdfItem = await screen.findByText(/خروجی PDF/);
    fireEvent.click(pdfItem);
    expect(pdfSpy).toHaveBeenCalledTimes(1);
  });

  it("renders typed DataTable with columns and data", () => {
    interface Person {
      id: number;
      name: string;
      role: string;
    }
    const data: Person[] = [
      { id: 1, name: "حسین", role: "مدیر مالی" },
      { id: 2, name: "مهسا", role: "حسابدار" },
    ];

    render(
      <DataTable
        title="تیم مالی"
        columns={[
          { key: "name", header: "نام" },
          { key: "role", header: "نقش" },
        ]}
        data={data}
      />
    );

    expect(screen.getByText("حسین")).toBeInTheDocument();
    expect(screen.getByText("مدیر مالی")).toBeInTheDocument();
    expect(screen.getByText("مهسا")).toBeInTheDocument();
  });
});

it("archives the selected original before passing parsed rows to a table import", async () => {
  const calls: string[] = [];
  const archive = vi.fn(async () => { calls.push("archive"); });
  const ingest = vi.fn(() => { calls.push("import"); });
  render(
    <TableImportArchiveContext.Provider value={archive}>
      <Table onImport={ingest} title="نمونه" />
    </TableImportArchiveContext.Provider>,
  );

  fireEvent.click(screen.getByLabelText("ورود اطلاعات از اکسل"));
  const file = new File(["code,name\n101,Sample"], "import.csv", { type: "text/csv" });
  const chooser = screen.getByRole("dialog").querySelector("input[type=file]")!;
  fireEvent.change(chooser, { target: { files: [file] } });
  await screen.findByText(/پیش‌نمایش داده‌های خوانده‌شده/);
  fireEvent.click(screen.getByRole("button", { name: "تأیید و ورود به جدول" }));

  await waitFor(() => expect(calls).toEqual(["archive", "import"]));
  expect(archive).toHaveBeenCalledWith(file);
  expect(ingest).toHaveBeenCalledWith(expect.objectContaining({ file, totalRows: 1 }));
});

it("filters across pages before paginating and resets to the first page", () => {
  const items = Array.from({ length: 30 }, (_, index) => ({
    id: index,
    reference: `سند ${index + 1}`,
  }));
  render(
    <ColumnFilteredTable
      label="اسناد"
      columns={[{ label: "مرجع", value: (row) => row.reference }]}
      rows={items}
      emptyTitle="سندی ثبت نشده"
      renderRow={(row) => <TableRow key={row.id}><TableCell>{row.reference}</TableCell></TableRow>}
    />,
  );

  expect(screen.queryByText("سند 30")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "فیلتر ستون مرجع" }));
  fireEvent.change(screen.getByRole("textbox", { name: "شامل متن" }), { target: { value: "سند ۳۰" } });
  fireEvent.click(screen.getByRole("button", { name: "اعمال" }));
  expect(screen.getByText("سند 30")).toBeVisible();
  expect(screen.queryByRole("button", { name: "بعدی" })).not.toBeInTheDocument();
});

it("resolves AI column mappings in TableImportDialog and forwards columnMapping on import", async () => {
  const mapColumns = vi.fn(async () => ({
    target_type: "dimensions",
    mapping: { name: "عنوان دلخواه", kind: "دسته" },
    source: "ai" as const,
    model_state: "completed",
    fields: [
      { key: "name", label: "نام بُعد", required: true },
      { key: "kind", label: "نوع بُعد", required: false },
    ],
  }));
  const ingest = vi.fn();

  render(
    <TableImportColumnMapperContext.Provider value={mapColumns}>
      <Table onImport={ingest} importTarget="dimensions" title="ابعاد" />
    </TableImportColumnMapperContext.Provider>,
  );

  fireEvent.click(screen.getByLabelText("ورود اطلاعات از اکسل"));
  const file = new File(["\uFEFFعنوان دلخواه,دسته\nپروژه آلفا,پروژه"], "dims.csv", { type: "text/csv" });
  const chooser = screen.getByRole("dialog").querySelector("input[type=file]")!;
  fireEvent.change(chooser, { target: { files: [file] } });

  await screen.findByText("تشخیص هوش مصنوعی");
  expect(mapColumns).toHaveBeenCalledWith(
    expect.objectContaining({
      target_type: "dimensions",
      headers: ["عنوان دلخواه", "دسته"],
    }),
  );

  fireEvent.click(screen.getByRole("button", { name: "تأیید و ورود به جدول" }));
  await waitFor(() =>
    expect(ingest).toHaveBeenCalledWith(
      expect.objectContaining({
        columnMapping: { name: "عنوان دلخواه", kind: "دسته" },
      }),
    ),
  );

  expect(
    resolveImportedColumnIndex(
      {
        headers: ["ستون الف", "ستون ب"],
        rows: [],
        totalRows: 0,
        columnMapping: { name: "ستون ب" },
      },
      "name",
      ["نام"],
    ),
  ).toBe(1);
});

it("preserves React row order when child rows are dynamically inserted in unsorted tree tables", () => {
  const { rerender, container } = render(
    <Table title="درختی">
      <TableHeader>
        <TableRow>
          <TableHead>کد</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        <TableRow key="g1"><TableCell>1</TableCell></TableRow>
        <TableRow key="g2"><TableCell>2</TableCell></TableRow>
        <TableRow key="g3"><TableCell>3</TableCell></TableRow>
      </TableBody>
    </Table>,
  );

  rerender(
    <Table title="درختی">
      <TableHeader>
        <TableRow>
          <TableHead>کد</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        <TableRow key="g1"><TableCell>1</TableCell></TableRow>
        <TableRow key="g1-1"><TableCell>101</TableCell></TableRow>
        <TableRow key="g1-2"><TableCell>102</TableCell></TableRow>
        <TableRow key="g2"><TableCell>2</TableCell></TableRow>
        <TableRow key="g3"><TableCell>3</TableCell></TableRow>
      </TableBody>
    </Table>,
  );

  const cells = Array.from(container.querySelectorAll("tbody td")).map((td) => td.textContent);
  expect(cells).toEqual(["1", "101", "102", "2", "3"]);
});

it("always renders toolbar with fullscreen on ColumnFilteredTable and minimal Table", () => {
  const { unmount } = render(
    <ColumnFilteredTable
      label="فهرست اسناد"
      columns={[{ label: "مرجع", value: (row: { ref: string }) => row.ref }]}
      rows={[{ ref: "1001" }]}
      emptyTitle="خالی"
      renderRow={(row) => <TableRow key={row.ref}><TableCell>{row.ref}</TableCell></TableRow>}
    />,
  );
  expect(screen.getByRole("button", { name: "نمایش تمام صفحه" })).toBeInTheDocument();
  unmount();

  render(
    <Table title="جدول فشرده" toolbarSearch={false} toolbarExport={false}>
      <TableHeader>
        <TableRow><TableHead>ستون</TableHead></TableRow>
      </TableHeader>
      <TableBody>
        <TableRow><TableCell>مقدار</TableCell></TableRow>
      </TableBody>
    </Table>,
  );
  expect(screen.getByRole("button", { name: "نمایش تمام صفحه" })).toBeInTheDocument();
  expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "دانلود خروجی اکسل و PDF" })).not.toBeInTheDocument();
});

it("supports multi-row selection, select-all, and confirmed batch delete on DataTable", async () => {
  const onBatchDelete = vi.fn().mockResolvedValue(undefined);
  const rows = [
    { id: "1", name: "ردیف اول", locked: false },
    { id: "2", name: "ردیف دوم", locked: true },
    { id: "3", name: "ردیف سوم", locked: false },
  ];

  render(
    <DataTable
      title="جدول نمونه"
      columns={[{ key: "name", header: "عنوان" }]}
      data={rows}
      batchSelection={{
        isSelectable: (row) => !row.locked,
        actions: [
          {
            id: "delete",
            label: "حذف انتخاب‌شده‌ها",
            kind: "delete",
            danger: true,
            confirm: {
              title: (selected) => `حذف ${selected.length} ردیف`,
              confirmLabel: "تأیید حذف",
            },
            onAction: onBatchDelete,
          },
        ],
      }}
    />,
  );

  // Only 2 selectable rows + 1 select-all header checkbox = 3 checkboxes
  const checkboxes = screen.getAllByRole("checkbox");
  expect(checkboxes).toHaveLength(3);

  // Select all selectable rows
  fireEvent.click(screen.getByRole("checkbox", { name: "انتخاب همه ردیف‌ها" }));
  expect(screen.getByText("۲ ردیف انتخاب شده")).toBeInTheDocument();

  // Trigger batch delete -> opens ConfirmDialog
  fireEvent.click(screen.getByRole("button", { name: "حذف انتخاب‌شده‌ها" }));
  expect(await screen.findByText("حذف 2 ردیف")).toBeInTheDocument();

  // Confirm deletion
  fireEvent.click(screen.getByRole("button", { name: "تأیید حذف" }));
  await waitFor(() => {
    expect(onBatchDelete).toHaveBeenCalledTimes(1);
    expect(onBatchDelete).toHaveBeenCalledWith([
      { id: "1", name: "ردیف اول", locked: false },
      { id: "3", name: "ردیف سوم", locked: false },
    ]);
  });
});

it("supports batch selection and action on ColumnFilteredTable", async () => {
  const onArchive = vi.fn().mockResolvedValue(undefined);
  const rows = [
    { id: "a", title: "آیتم الف" },
    { id: "b", title: "آیتم ب" },
  ];

  render(
    <ColumnFilteredTable
      label="فهرست آیتم‌ها"
      columns={[{ label: "عنوان", value: (row) => row.title }]}
      rows={rows}
      emptyTitle="خالی"
      renderRow={(row) => (
        <TableRow key={row.id}>
          <TableCell>{row.title}</TableCell>
        </TableRow>
      )}
      batchSelection={{
        getRowId: (row) => row.id,
        actions: [
          {
            id: "archive",
            label: "بایگانی",
            kind: "archive",
            onAction: onArchive,
          },
        ],
      }}
    />,
  );

  const rowCheckboxes = screen.getAllByRole("checkbox", { name: "انتخاب ردیف" });
  expect(rowCheckboxes).toHaveLength(2);
  fireEvent.click(rowCheckboxes[0]);
  expect(screen.getByText("۱ ردیف انتخاب شده")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "بایگانی" }));
  await waitFor(() => {
    expect(onArchive).toHaveBeenCalledWith([{ id: "a", title: "آیتم الف" }]);
  });
});
