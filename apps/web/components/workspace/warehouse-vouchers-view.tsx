"use client";

import { PackageIcon, PlusIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState, StatusMessage } from "@/components/ui/content-states";
import { Drawer } from "@/components/ui/drawer";
import { CursorPagination } from "@/components/ui/pagination";
import {
  Table,
  TableBody,
  TableCell,
  TableEmptyCell,
  TableHead,
  TableHeader,
  TableRow,
  TableRowHeader,
  resolveImportedColumnIndex,
  type ParsedTableImport,
} from "@/components/ui/table";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { useWarehouseVouchers } from "@/hooks/use-warehouse-vouchers";
import { useWorkspace } from "@/hooks/workspace";
import { api } from "@/lib/api";
import { tehranToday } from "@/lib/date-utils";
import { parseImportDate, parseImportNumber, runBatchImport } from "@/lib/excel-import-helpers";
import { canViewPath } from "@/lib/module-access";
import { displayDate, persian } from "@/lib/utils";
import { voucherLabels, voucherStates, type VoucherDirection, type WarehouseVoucherOptions } from "@/lib/warehouse-vouchers";
import { NoCompany, PageHeader, Panel } from "./page-parts";
import { WarehouseVoucherForm } from "./warehouse-voucher-form";

export function WarehouseVouchersView({ direction }: { direction: VoucherDirection }) {
  const workspace = useWorkspace();
  if (!workspace.company) return <NoCompany />;
  return <VoucherList key={`${workspace.user?.id}:${workspace.company.id}:${workspace.periodId}:${direction}`}
    direction={direction} hasPeriod={workspace.periods.some((period) => period.id === workspace.periodId)}
    canReview={canViewPath(workspace.company, "/accounting")} />;
}

function VoucherList({ direction, canReview, hasPeriod }: { direction: VoucherDirection; canReview: boolean; hasPeriod: boolean }) {
  const view = useWarehouseVouchers(direction);
  const workspace = useWorkspace();
  const { vouchers, options } = view;
  const labels = voucherLabels[direction];

  const handleImportExcel = async (parsed: ParsedTableImport) => {
    if (!options.data?.can_create || !workspace.company || !parsed.rows.length) return;
    const refIdx = resolveImportedColumnIndex(parsed, "reference", ["شماره مرجع", "مرجع", "شماره سند", "reference"]);
    const dateIdx = resolveImportedColumnIndex(parsed, "date", ["تاریخ", "تاریخ سند", "date"]);
    const whIdx = resolveImportedColumnIndex(parsed, "warehouse_name", ["انبار", "نام انبار", "warehouse", "warehouse_name"]);
    const itemIdx = resolveImportedColumnIndex(parsed, "item_name", ["کالا", "نام کالا", "کد کالا", "item", "item_name"]);
    const qtyIdx = resolveImportedColumnIndex(parsed, "quantity", ["تعداد", "مقدار", "quantity", "qty"]);
    const costIdx = resolveImportedColumnIndex(parsed, "unit_cost_irr", ["بهای واحد", "فی", "قیمت واحد", "unit_cost_irr"]);
    const descIdx = resolveImportedColumnIndex(parsed, "description", ["شرح", "توضیحات", "description"]);

    const warehouses = options.data.warehouses ?? [];
    const itemsList = options.data.items ?? [];
    const fallbackWh = warehouses[0];
    if (!fallbackWh) return;

    type VoucherGroup = {
      warehouse_id: string;
      date: string;
      reference: string;
      description: string;
      items: { item_id: string; quantity: number; unit_cost_irr?: string }[];
    };
    const groups = new Map<string, VoucherGroup>();
    const fallbackDate = tehranToday();

    for (const row of parsed.rows) {
      const rawItem = itemIdx >= 0 ? String(row[itemIdx] ?? "").trim().toLowerCase() : "";
      const item = itemsList.find((i) => i.value.toLowerCase() === rawItem || i.label.toLowerCase().includes(rawItem) && rawItem !== "");
      const qtyVal = qtyIdx >= 0 ? parseImportNumber(row[qtyIdx]) : NaN;
      if (!item || !Number.isFinite(qtyVal) || qtyVal <= 0) continue;

      const rawWh = whIdx >= 0 ? String(row[whIdx] ?? "").trim().toLowerCase() : "";
      const wh = (rawWh ? warehouses.find((w) => w.value.toLowerCase() === rawWh || w.label.toLowerCase().includes(rawWh)) : null) ?? fallbackWh;
      const date = (dateIdx >= 0 ? parseImportDate(row[dateIdx]) : null) ?? fallbackDate;
      const ref = refIdx >= 0 ? String(row[refIdx] ?? "").trim() : "";
      const desc = descIdx >= 0 ? String(row[descIdx] ?? "").trim() : "";
      const costVal = costIdx >= 0 ? parseImportNumber(row[costIdx]) : NaN;
      const key = ref || `${date}|${wh.value}`;

      let grp = groups.get(key);
      if (!grp) {
        grp = { warehouse_id: wh.value, date, reference: ref, description: desc, items: [] };
        groups.set(key, grp);
      }
      grp.items.push({
        item_id: item.value,
        quantity: Math.round(qtyVal),
        ...(Number.isFinite(costVal) && costVal >= 0 ? { unit_cost_irr: String(Math.round(costVal)) } : {}),
      });
    }

    const endpoint = direction === "receipts" ? "accounting/inventory/vouchers/receipts" : "accounting/inventory/vouchers/issues";
    await runBatchImport(
      Array.from(groups.values()),
      (body) =>
        api(workspace.companyPath(endpoint)!, {
          method: "POST",
          body: {
            ...body,
            period_id: workspace.periodId || undefined,
            voucher_type: "other",
          },
        }),
      direction === "receipts" ? "رسید انبار" : "خروج انبار",
      () => vouchers.refresh(),
    );
  };

  return (
    <>
      <PageHeader title={labels.title} icon={PackageIcon}
        action={options.data?.can_create && (
          <Button onClick={view.open}>
            <PlusIcon aria-hidden size={18} />
            {labels.add}
          </Button>
        )} />
      {options.error && <ErrorState message={options.error.message} />}
      <Panel>
        {vouchers.loading ? (
          <LoadingState variant="table" />
        ) : vouchers.error ? (
          <ErrorState message={vouchers.error.message} />
        ) : (
          <>
            <Table
              aria-label={labels.title}
              title={labels.title}
              columnControls={false}
              importTarget="warehouse_vouchers"
              onImport={options.data?.can_create ? handleImportExcel : undefined}
            >
              <TableHeader>
                <TableRow>
                  <TableHead>شماره سند</TableHead>
                  <TableHead>تاریخ</TableHead>
                  <TableHead>{labels.warehouse}</TableHead>
                  <TableHead numeric>تعداد اقلام</TableHead>
                  <TableHead>شماره مرجع</TableHead>
                  <TableHead>شرح</TableHead>
                  <TableHead>وضعیت</TableHead>
                  {canReview && <TableHead>عملیات</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {vouchers.data?.items.length ? vouchers.data.items.map((row) => (
                  <TableRow key={row.id}>
                    <TableRowHeader><bdi>{row.source_reference}</bdi></TableRowHeader>
                    <TableCell>{displayDate(row.date)}</TableCell>
                    <TableCell>{row.warehouse_name}</TableCell>
                    <TableCell numeric>{persian(row.item_count)}</TableCell>
                    <TableCell><bdi>{row.reference || "—"}</bdi></TableCell>
                    <TableCell className="max-w-64 whitespace-normal wrap-anywhere">{row.description}</TableCell>
                    <TableCell><Badge tone={voucherStates[row.state].tone}>{voucherStates[row.state].label}</Badge></TableCell>
                    {canReview && <TableCell>
                      {row.state === "draft" && row.draft_id ? (
                        <TableRowActions label={`عملیات سند ${row.source_reference}`}>
                          <TableRowAction kind="view" href={`/accounting?review_draft=${encodeURIComponent(row.draft_id)}`}>
                            مشاهده پیش‌نویس
                          </TableRowAction>
                        </TableRowActions>
                      ) : "—"}
                    </TableCell>}
                  </TableRow>
                )) : <TableEmptyCell colSpan={canReview ? 8 : 7} title={labels.empty} />}
              </TableBody>
            </Table>
            <CursorPagination {...vouchers} />
          </>
        )}
      </Panel>
      {view.editor.generation > 0 && options.data && (
        options.data.items.length && options.data.warehouses.length ? (
          <WarehouseVoucherForm key={view.editor.generation} open={view.editor.open}
            direction={direction} options={options.data} onClose={view.close} onCreated={view.onCreated} />
        ) : (
          <VoucherPrerequisites open={view.editor.open} hasPeriod={hasPeriod}
            options={options.data} onClose={view.close} title={labels.add} />
        )
      )}
    </>
  );
}

function VoucherPrerequisites({ options, open, onClose, title }: {
  options: WarehouseVoucherOptions;
  open: boolean;
  hasPeriod: boolean;
  onClose: () => void;
  title: string;
}) {
  return (
    <Drawer open={open} title={title} onOpenChange={(open) => { if (!open) onClose(); }}>
      {!options.items.length && <StatusMessage>کالای انباری فعال تعریف کنید.</StatusMessage>}
      {!options.warehouses.length && <StatusMessage>انبار فعال تعریف کنید.</StatusMessage>}
    </Drawer>
  );
}
