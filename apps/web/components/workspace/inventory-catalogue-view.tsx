"use client";

import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import {
  BarcodeIcon,
  PackageIcon,
  PencilSimpleIcon,
  PlusIcon,
  StorefrontIcon,
  TrashIcon,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Pagination } from "@/components/ui/pagination";
import { Switch } from "@/components/ui/switch";
import { Select } from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableEmptyCell,
  TableHead,
  TableHeader,
  TableRow,
  TableRowHeader,
  TableSelectAllHead,
  TableSelectCell,
} from "@/components/ui/table";
import { useInventoryCatalogue } from "@/hooks/use-inventory";
import { useTableSelection } from "@/hooks/use-table-selection";
import { useWorkspace } from "@/hooks/workspace";
import { api } from "@/lib/api";
import { runBatchRowAction } from "@/lib/table-batch";
import { persian } from "@/lib/utils";
import type { InventoryCatalogue, InventoryItemKind } from "@/lib/inventory";
import { NoCompany, PageHeader, Panel } from "./page-parts";
import { ItemWarehousesDialog } from "./item-warehouses-dialog";

export function InventoryCatalogueView({ entity }: { entity: InventoryCatalogue }) {
  const workspace = useWorkspace();
  return workspace.company ? (
    <Catalogue key={`${workspace.user?.id}:${workspace.company.id}:${entity}`} entity={entity} />
  ) : <NoCompany />;
}

function Catalogue({ entity }: { entity: InventoryCatalogue }) {
  const workspace = useWorkspace();
  const view = useInventoryCatalogue(entity);
  const isItem = entity === "items";
  const singular = isItem ? "کالا" : "انبار";
  const selection = useTableSelection(view.rows, {
    getRowId: (entry) => entry.record.id,
    isSelectable: (entry) => view.canManage && !entry.hasMovements,
  });
  const addLabel = isItem ? "افزودن کالا یا خدمت" : "افزودن انبار";
  const addAction = view.canAdd && (
    <Button onClick={() => view.show()}>
      <PlusIcon size={18} aria-hidden />
      {addLabel}
    </Button>
  );
  return (
    <>
      <PageHeader
        title={isItem ? "کالاها" : "انبارها"}
        icon={isItem ? BarcodeIcon : StorefrontIcon}
        action={addAction}
      />
      <Panel>
        {view.inventory.loading || view.units.loading ? (
          <LoadingState variant="panels" />
        ) : view.inventory.error || view.units.error ? (
          <ErrorState
            message={(view.inventory.error ?? view.units.error)?.message}
          />
        ) : (
          <>
            <Table
              title={isItem ? "فهرست کالاها" : "فهرست انبارها"}
              aria-label={isItem ? "فهرست کالاها" : "فهرست انبارها"}
              importTarget={isItem ? "inventory_items" : "inventory_warehouses"}
              onImport={view.canAdd ? view.previewImport : undefined}
              batchSelection={
                view.canManage
                  ? {
                      selectedCount: selection.selectedCount,
                      selectedRows: selection.selectedRows,
                      onClear: selection.clear,
                      actions: [
                        {
                          id: "delete",
                          label: "حذف انتخاب‌شده‌ها",
                          kind: "delete",
                          danger: true,
                          confirm: {
                            title: (selected) => `حذف ${persian(selected.length)} ${singular}`,
                            description: `فقط ${isItem ? "کالاها" : "انبارها"}ی بدون گردش انبار قابل حذف هستند.`,
                            confirmLabel: "حذف",
                          },
                          onAction: async (selected) => {
                            const inventoryPath = isItem ? "inventory/items" : "inventory/warehouses";
                            const { succeededIds } = await runBatchRowAction(
                              selected,
                              (entry) =>
                                api(workspace.companyPath(`${inventoryPath}/${entry.record.id}`)!, {
                                  method: "DELETE",
                                  version: entry.record.version,
                                }),
                              {
                                getId: (entry) => entry.record.id,
                                itemLabel: singular,
                                verb: "حذف",
                                onDone: view.inventory.refresh,
                              },
                            );
                            selection.removeIds(succeededIds);
                          },
                        },
                      ],
                    }
                  : undefined
              }
            >
              <TableHeader>
                <TableRow>
                  {view.canManage && (
                    <TableSelectAllHead
                      checked={selection.headerChecked}
                      onCheckedChange={(checked) => selection.toggleAll(checked)}
                      disabled={selection.selectableRows.length === 0}
                    />
                  )}
                  <TableHead>نام {singular}</TableHead>
                  <TableHead>کد</TableHead>
                  {isItem && <><TableHead>نوع</TableHead><TableHead>واحد پایه</TableHead><TableHead>واحد فرعی</TableHead><TableHead>ارزش افزوده</TableHead></>}
                  <TableHead>وضعیت</TableHead>
                  <TableHead>عملیات</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {view.rows.length ? view.rows.map((entry) => {
                  const { record: row, hasMovements } = entry;
                  return (
                  <TableRow key={row.id} selected={selection.isSelected(entry)}>
                    {view.canManage && (
                      <TableSelectCell
                        selectable={!hasMovements}
                        checked={selection.isSelected(entry)}
                        onCheckedChange={(checked) => selection.toggleRow(entry, checked)}
                        label={`انتخاب ${row.name}`}
                      />
                    )}
                    <TableRowHeader>{row.name}</TableRowHeader>
                    <TableCell><bdi>{row.code}</bdi></TableCell>
                    {isItem && (
                      <>
                        <TableCell>{"item_kind" in row && row.item_kind === "service" ? "خدمت" : "کالا"}</TableCell>
                        <TableCell>{"base_unit" in row && row.base_unit ? row.base_unit : "عدد"}</TableCell>
                        <TableCell>{"secondary_unit" in row && row.secondary_unit ? row.secondary_unit : "—"}</TableCell>
                        <TableCell>
                          <Badge tone={"is_vat_subject" in row && row.is_vat_subject ? "primary" : "neutral"}>
                            {"is_vat_subject" in row && row.is_vat_subject ? "مشمول (۱۰٪)" : "غیرمشمول"}
                          </Badge>
                        </TableCell>
                      </>
                    )}
                    <TableCell>
                      <Badge tone={row.active ? "success" : "neutral"}>{row.active ? "فعال" : "غیرفعال"}</Badge>
                    </TableCell>
                    <TableCell>
                      <TableRowActions label={`عملیات ${row.name}`}>
                        {!isItem && (
                          <TableRowAction
                            href={`/accounting/inventory?warehouse_id=${encodeURIComponent(row.id)}`}
                            kind="view"
                          >
                            مشاهده موجودی
                          </TableRowAction>
                        )}
                        {isItem && "inventory_account_id" in row && row.item_kind !== "service" && (
                          <TableRowAction
                            onClick={() => view.itemWarehouses.show(row)}
                          >
                            {view.canManage && row.active ? "اتصال به انبار" : "انبارهای کالا"}
                          </TableRowAction>
                        )}
                        {view.canManage && (
                          <>
                            <TableRowAction
                              aria-label={`ویرایش ${row.name}`}
                              onClick={() => view.show(row)}
                              icon={<PencilSimpleIcon size={18} aria-hidden />}
                            >
                              ویرایش
                            </TableRowAction>
                            <TableRowAction
                              disabled={hasMovements}
                              aria-label={hasMovements ? `حذف ${row.name} به‌دلیل گردش انبار ممکن نیست` : `حذف ${row.name}`}
                              onClick={() => view.confirmRemove(row)}
                              icon={<TrashIcon size={18} aria-hidden />}
                              danger
                            >
                              {hasMovements ? "غیرقابل حذف (دارای گردش)" : "حذف"}
                            </TableRowAction>
                          </>
                        )}
                      </TableRowActions>
                    </TableCell>
                  </TableRow>
                  );
                }) : (
                  <TableEmptyCell
                    colSpan={(isItem ? 8 : 4) + (view.canManage ? 1 : 0)}
                    title={isItem ? "کالایی تعریف نشده" : "انباری تعریف نشده"}
                  />
                )}
              </TableBody>
            </Table>
            <Pagination {...view.pagination} />
          </>
        )}
      </Panel>
      {isItem && <ItemWarehousesDialog view={view.itemWarehouses} />}
      <Drawer
        title={view.editing ? `ویرایش ${singular}` : addLabel}
        open={view.open}
        onOpenChange={(open) => {
          if (!open) view.close();
        }}
        footer={
          <Button
            form="inventory-catalogue"
            type="submit"
            busy={view.command.busy}
            disabled={!view.canSave}
          >
            ذخیره
          </Button>
        }
      >
        <Form
          id="inventory-catalogue"
          fieldErrors={view.command.error?.fields}
          onSubmit={(event) => {
            event.preventDefault();
            view.save();
          }}
        >
          
          <Field id="inventory-name" label={`نام ${singular}`} icon={isItem ? PackageIcon : StorefrontIcon}>
            <Input id="inventory-name" required maxLength={150} value={view.value.name}
              onChange={(event) => view.change({ name: event.target.value })} />
          </Field>
          {isItem && (
            <>
              <Field id="inventory-kind" name="item_kind" label="نوع قلم" required>
                <Select id="inventory-kind" value={view.value.item_kind} disabled={view.itemFieldsLocked}
                  options={[{ value: "goods", label: "کالا" }, { value: "service", label: "خدمت" }]}
                  onValueChange={(item_kind) => view.change({ item_kind: item_kind as InventoryItemKind })} />
              </Field>
              <Field id="inventory-base-unit" name="base_unit" label="واحد پایه" required>
                <Select id="inventory-base-unit" options={view.unitOptions} value={view.value.base_unit}
                  disabled={view.itemFieldsLocked}
                  {...ENTITY_CREATE_PROPS.inventoryUnit}
                  onValueChange={(base_unit) => view.change({ base_unit })} />
              </Field>
              <Field id="inventory-secondary-unit" name="secondary_unit" label="واحد فرعی (زیرمجموعه واحد اصلی)">
                <Select
                  id="inventory-secondary-unit"
                  options={view.secondaryUnitOptions}
                  value={view.value.secondary_unit || "__none__"}
                  {...ENTITY_CREATE_PROPS.inventoryUnit}
                  onValueChange={(unit) =>
                    view.change({
                      secondary_unit: unit === "__none__" ? "" : unit,
                      ...(unit === "__none__" ? { unit_conversion_factor: "" } : {}),
                    })
                  }
                />
              </Field>
              {view.value.secondary_unit && (
                <Field
                  id="inventory-conv-factor"
                  name="unit_conversion_factor"
                  label={`هر ۱ ${view.value.base_unit} معادل چند ${view.value.secondary_unit} است؟`}
                >
                  <Input
                    id="inventory-conv-factor"
                    dir="ltr"
                    inputMode="decimal"
                    placeholder="مثلاً 10"
                    value={view.value.unit_conversion_factor}
                    onChange={(e) => view.change({ unit_conversion_factor: e.target.value })}
                  />
                </Field>
              )}
              <div className="flex items-center justify-between gap-3 rounded-control border border-border/70 bg-canvas/40 px-3 py-2.5">
                <span className="text-sm">مشمول مالیات بر ارزش افزوده (۱۰٪)</span>
                <Switch
                  label="مشمول مالیات بر ارزش افزوده"
                  checked={view.value.is_vat_subject}
                  onCheckedChange={(is_vat_subject) => view.change({ is_vat_subject })}
                />
              </div>
            </>
          )}
          {view.editing && (
            <div className="flex items-center justify-between gap-3">
              <span>{singular} فعال</span>
              <Switch label={`${singular} فعال`} checked={view.value.active} onCheckedChange={(active) => view.change({ active })} />
            </div>
          )}
          <FormMessage error>{view.command.error?.message}</FormMessage>
        </Form>
      </Drawer>
      <Drawer
        open={view.importRows !== null}
        onOpenChange={(open) => { if (!open) view.closeImport(); }}
        title="پیش‌نمایش ورود اکسل"
        footer={<Button className="w-full" disabled={!view.importRows?.length || view.importRows.some((row) => !!row.error)}
          busy={view.importBusy} onClick={() => void view.confirmImport()}>ثبت ردیف‌ها</Button>}
      >
        <Table>
          <TableHeader><TableRow><TableHead>ردیف</TableHead><TableHead>نام</TableHead><TableHead>نتیجه بررسی</TableHead></TableRow></TableHeader>
          <TableBody>{view.importRows?.map((row) => (
            <TableRow key={row.row}><TableRowHeader>{persian(row.row)}</TableRowHeader>
              <TableCell>{row.name || "—"}</TableCell><TableCell>{row.error || "آماده ثبت"}</TableCell></TableRow>
          ))}</TableBody>
        </Table>
      </Drawer>
      <ConfirmDialog
        open={!!view.deleting}
        onOpenChange={(open) => { if (!open) view.cancelRemove(); }}
        title={`حذف ${singular}`}
        busy={view.command.busy}
        onConfirm={view.remove}
      >
        <p>«{view.deleting?.name}» حذف شود؟</p>
        <FormMessage error>{view.command.error?.message}</FormMessage>
      </ConfirmDialog>
    </>
  );
}
