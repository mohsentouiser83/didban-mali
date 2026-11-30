import { TableColumnSelect } from "@/components/ui/table-column-select";
import { Pagination } from "@/components/ui/pagination";
import { Field } from "@/components/ui/field";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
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
import type { useInventoryOverview } from "@/hooks/use-inventory";
import { displayDate, persian } from "@/lib/utils";
import { Panel } from "./page-parts";

type InventoryOverview = ReturnType<typeof useInventoryOverview>;

export function InventoryBalanceTable({ view }: { view: InventoryOverview }) {
  return (
    <Panel title="موجودی تعدادی کالا">
      <div className="mb-4 max-w-xs">
        <Field id="inventory-balance-as-of" label="تاریخ ارزیابی">
          <PersianDatePicker id="inventory-balance-as-of" value={view.asOf} onChange={view.chooseAsOf} />
        </Field>
      </div>
      <Table aria-label="موجودی ثبت‌شده کالاها" title="موجودی ثبت‌شده کالاها">
        <TableHeader>
          <TableRow>
            <TableHead columnControl={
              <TableColumnSelect columnTitle="کالا" value={view.itemId} onValueChange={view.chooseItem}
                searchable unfilteredValue={view.all} options={[
                  { value: view.all, label: "همه کالاها" },
                  ...(view.inventory.data?.items ?? []).filter((item) => item.item_kind !== "service").map(({ id, name }) => ({ value: id, label: name })),
                ]} />
            }>کالا</TableHead>
            <TableHead columnControl={
              <TableColumnSelect columnTitle="انبار" value={view.warehouseId} onValueChange={view.chooseWarehouse}
                searchable unfilteredValue={view.all} options={[
                  { value: view.all, label: "همه انبارها" },
                  ...(view.inventory.data?.warehouses ?? []).map(({ id, name }) => ({ value: id, label: name })),
                ]} />
            }>انبار</TableHead>
            <TableHead numeric columnFilter={view.balanceColumnFilter("quantity")}>تعداد موجودی</TableHead>
            <TableHead>تاریخ ارزیابی</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {view.balances.length ? (
            view.balances.map((row) => (
              <TableRow key={`${row.item_id}:${row.warehouse_id}`}>
                <TableRowHeader>
                  {view.itemNames.get(row.item_id) || "—"}
                </TableRowHeader>
                <TableCell>
                  {view.warehouseNames.get(row.warehouse_id) || "—"}
                </TableCell>
                <TableCell numeric className="font-medium">
                  {persian(row.quantity)} {view.itemUnits.get(row.item_id)}
                </TableCell>
                <TableCell className="whitespace-nowrap text-xs text-muted">
                  {displayDate(view.asOf)}
                </TableCell>
              </TableRow>
            ))
          ) : (
            <TableEmptyCell
              colSpan={4}
              title="موجودی ثبت‌شده‌ای در این دامنه نیست"
            />
          )}
        </TableBody>
      </Table>
      <Pagination {...view.balancePagination} />
    </Panel>
  );
}
