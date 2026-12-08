"use client";

import { useState } from "react";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import {
  Table,
  TableBody,
  TableCell,
  TableEmptyCell,
  TableHead,
  TableHeader,
  TableRow,
  TableRowHeader,
} from "@/components/ui/table";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import type { InventoryItem, InventoryWarehouse } from "@/lib/inventory";
import { amount, displayDate, persian } from "@/lib/utils";
import { Panel } from "./page-parts";

interface KardexRow {
  id: string;
  date: string;
  kind: string;
  source_reference: string;
  item_id: string;
  item_code: string;
  item_name: string;
  warehouse_id: string;
  warehouse_name: string;
  in_qty: number;
  out_qty: number;
  balance_qty: number;
  unit_cost_irr: string;
  in_value_irr: string;
  out_value_irr: string;
  balance_value_irr: string;
}

interface KardexResponse {
  items: KardexRow[];
  totals: {
    total_in_qty: number;
    total_out_qty: number;
    final_balance_qty: number;
    total_in_value_irr: string;
    total_out_value_irr: string;
    final_balance_value_irr: string;
  };
}

export function InventoryKardexPanel({
  items,
  warehouses,
  initialWarehouse = "",
}: {
  items: InventoryItem[];
  warehouses: InventoryWarehouse[];
  initialWarehouse?: string;
}) {
  const workspace = useWorkspace();
  const [warehouseId, setWarehouseId] = useState(initialWarehouse);
  const [itemId, setItemId] = useState("");
  const params = new URLSearchParams();
  if (warehouseId) params.set("warehouse_id", warehouseId);
  if (itemId) params.set("item_id", itemId);
  const query = params.toString();
  const kardex = useResource<KardexResponse>(
    workspace.companyPath(`accounting/inventory/kardex${query ? `?${query}` : ""}`),
  );

  const whOptions = [
    { value: "", label: "همه انبارها" },
    ...warehouses.map((w) => ({ value: w.id, label: `${w.code} · ${w.name}` })),
  ];
  const itemOptions = [
    { value: "", label: "همه کالاها" },
    ...items
      .filter((i) => i.item_kind !== "service")
      .map((i) => ({ value: i.id, label: `${i.code} · ${i.name}` })),
  ];

  const rows = kardex.data?.items ?? [];
  const totals = kardex.data?.totals;

  return (
    <Panel title="کاردکس انبار (تعدادی و ریالی)">
      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <Field id="kardex-warehouse" label="فیلتر انبار">
          <Select
            id="kardex-warehouse"
            searchable
            value={warehouseId}
            options={whOptions}
            onValueChange={setWarehouseId}
            {...ENTITY_CREATE_PROPS.warehouse}
          />
        </Field>
        <Field id="kardex-item" label="فیلتر کالا">
          <Select
            id="kardex-item"
            searchable
            value={itemId}
            options={itemOptions}
            onValueChange={setItemId}
            {...ENTITY_CREATE_PROPS.item}
          />
        </Field>
      </div>
      {kardex.loading ? (
        <LoadingState variant="table" label="در حال محاسبه کاردکس" />
      ) : kardex.error ? (
        <ErrorState message={kardex.error.message} />
      ) : (
        <Table title="گزارش کاردکس انبار" aria-label="کاردکس انبار">
          <TableHeader>
            <TableRow>
              <TableHead>تاریخ</TableHead>
              <TableHead>سند / مرجع</TableHead>
              <TableHead>کالا</TableHead>
              <TableHead>انبار</TableHead>
              <TableHead numeric>وارده (تعداد)</TableHead>
              <TableHead numeric>صادره (تعداد)</TableHead>
              <TableHead numeric>مانده (تعداد)</TableHead>
              <TableHead numeric>فی (ریال)</TableHead>
              <TableHead numeric>مبلغ وارده (ریال)</TableHead>
              <TableHead numeric>مبلغ صادره (ریال)</TableHead>
              <TableHead numeric>مانده ریالی</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length ? (
              <>
                {rows.map((r) => (
                  <TableRow key={r.id}>
                    <TableRowHeader className="whitespace-nowrap">
                      {displayDate(r.date)}
                    </TableRowHeader>
                    <TableCell>
                      <bdi>{r.source_reference}</bdi>
                    </TableCell>
                    <TableCell>{r.item_name}</TableCell>
                    <TableCell>{r.warehouse_name}</TableCell>
                    <TableCell numeric>{r.in_qty ? persian(r.in_qty) : "—"}</TableCell>
                    <TableCell numeric>{r.out_qty ? persian(r.out_qty) : "—"}</TableCell>
                    <TableCell numeric className="font-medium">
                      {persian(r.balance_qty)}
                    </TableCell>
                    <TableCell numeric>{amount(r.unit_cost_irr)}</TableCell>
                    <TableCell numeric>
                      {r.in_value_irr !== "0" ? amount(r.in_value_irr) : "—"}
                    </TableCell>
                    <TableCell numeric>
                      {r.out_value_irr !== "0" ? amount(r.out_value_irr) : "—"}
                    </TableCell>
                    <TableCell numeric className="font-medium">
                      {amount(r.balance_value_irr)}
                    </TableCell>
                  </TableRow>
                ))}
                {totals && (
                  <TableRow className="bg-canvas/70 font-medium">
                    <TableCell colSpan={4}>جمع کل</TableCell>
                    <TableCell numeric>{persian(totals.total_in_qty)}</TableCell>
                    <TableCell numeric>{persian(totals.total_out_qty)}</TableCell>
                    <TableCell numeric>{persian(totals.final_balance_qty)}</TableCell>
                    <TableCell numeric>—</TableCell>
                    <TableCell numeric>{amount(totals.total_in_value_irr)}</TableCell>
                    <TableCell numeric>{amount(totals.total_out_value_irr)}</TableCell>
                    <TableCell numeric>{amount(totals.final_balance_value_irr)}</TableCell>
                  </TableRow>
                )}
              </>
            ) : (
              <TableEmptyCell colSpan={11} title="گردشی برای کاردکس ثبت نشده است." />
            )}
          </TableBody>
        </Table>
      )}
    </Panel>
  );
}
