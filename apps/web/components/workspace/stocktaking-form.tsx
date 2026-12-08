"use client";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState, StatusMessage } from "@/components/ui/content-states";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input, Textarea } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { Table, TableBody, TableCell, TableEmptyCell, TableHead, TableHeader, TableRow, TableRowHeader } from "@/components/ui/table";
import { useStocktakingForm } from "@/hooks/use-stocktaking";
import type { StocktakingOptions } from "@/lib/stocktaking";
import { persian } from "@/lib/utils";

export function StocktakingForm({ options, open, onClose, onCreated }: {
  options: StocktakingOptions;
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const view = useStocktakingForm(options, onCreated);
  const { form, errors, command, sheet, change } = view;

  return (
    <Drawer
      open={open}
      title="انبارگردانی جدید"
      className="sm:max-w-3xl"
      onOpenChange={(next) => {
        if (!next && !command.busy) onClose();
      }}
    >
      <Form onSubmit={(event) => { event.preventDefault(); view.save(); }} fieldErrors={command.error?.fields}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field id="stocktaking-date" name="date" label="تاریخ انبارگردانی" required error={errors.date}>
            <PersianDatePicker label="تاریخ انبارگردانی" value={form.date} onChange={(value) => change("date", value)} />
          </Field>
          <Field id="stocktaking-warehouse" name="warehouse_id" label="انبار" required error={errors.warehouseId}>
            <Select
              value={form.warehouseId}
              options={options.warehouses}
              searchable
              {...ENTITY_CREATE_PROPS.warehouse}
              onValueChange={(value) => change("warehouseId", value)}
            />
          </Field>
          <div className="sm:col-span-2">
            <Field id="stocktaking-reference" name="reference" label="شماره مرجع">
              <Input value={form.reference} maxLength={120} onChange={(event) => change("reference", event.target.value)} />
            </Field>
          </div>
          <Field id="stocktaking-shortage-acc" name="shortage_account_id" label="حساب کسری انبار (بهای تمام‌شده)">
            <Select
              id="stocktaking-shortage-acc"
              searchable
              value={form.shortageAccountId}
              options={view.accountOptions}
              {...ENTITY_CREATE_PROPS.account}
              onValueChange={(value) => change("shortageAccountId", value)}
            />
          </Field>
          <Field id="stocktaking-surplus-acc" name="surplus_account_id" label="حساب اضافی انبار (بهای تمام‌شده)">
            <Select
              id="stocktaking-surplus-acc"
              searchable
              value={form.surplusAccountId}
              options={view.accountOptions}
              {...ENTITY_CREATE_PROPS.account}
              onValueChange={(value) => change("surplusAccountId", value)}
            />
          </Field>
        </div>

        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm font-medium">برگه شمارش کالاها</span>
            {view.lines.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="neutral">{persian(view.lines.length)} قلم</Badge>
                {view.summary.shortages > 0 && (
                  <Badge tone="danger">{persian(view.summary.shortages)} کسری</Badge>
                )}
                {view.summary.surpluses > 0 && (
                  <Badge tone="success">{persian(view.summary.surpluses)} اضافه</Badge>
                )}
              </div>
            )}
          </div>

          {sheet.loading ? (
            <LoadingState variant="table" />
          ) : sheet.error ? (
            <ErrorState message={sheet.error.message} />
          ) : view.lines.length === 0 ? (
            <StatusMessage>کالای فعالی برای شمارش یافت نشد.</StatusMessage>
          ) : (
            <Table aria-label="برگه شمارش کالاها" title="برگه شمارش کالاها" columnControls={false}>
              <TableHeader>
                <TableRow>
                  <TableHead>کالا</TableHead>
                  <TableHead numeric>موجودی سیستم</TableHead>
                  <TableHead>شمارش فیزیکی</TableHead>
                  <TableHead>فی بهای تمام‌شده (ریال)</TableHead>
                  <TableHead>مغایرت</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {view.lines.length ? view.lines.map((line) => {
                  const parsed = Number.parseInt(line.countedQuantity || "0", 10);
                  const diff = line.countedQuantity === "" || Number.isNaN(parsed)
                    ? 0
                    : parsed - line.item.system_quantity;
                  const qtyError = errors[`qty-${line.item.item_id}`];
                  return (
                    <TableRow key={line.item.item_id}>
                      <TableRowHeader>
                        <div className="min-w-0">
                          <div className="font-medium">{line.item.item_name}</div>
                          <div className="text-xs text-muted-foreground">
                            <bdi>{line.item.item_code}</bdi> · {line.item.base_unit}
                          </div>
                        </div>
                      </TableRowHeader>
                      <TableCell numeric>{persian(line.item.system_quantity)}</TableCell>
                      <TableCell>
                        <div className="min-w-24 space-y-1">
                          <Input
                            aria-label={`شمارش فیزیکی ${line.item.item_name}`}
                            inputMode="numeric"
                            value={persian(line.countedQuantity)}
                            onChange={(event) => view.changeCount(line.item.item_id, event.target.value)}
                          />
                          {qtyError && <p className="text-xs text-danger">{qtyError}</p>}
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="min-w-24">
                          <Input
                            aria-label={`فی بهای تمام‌شده ${line.item.item_name}`}
                            dir="ltr"
                            inputMode="numeric"
                            placeholder="فی (ریال)"
                            value={line.unitCostIrr}
                            onChange={(event) => view.changeCost(line.item.item_id, event.target.value)}
                          />
                        </div>
                      </TableCell>
                      <TableCell>
                        {diff < 0 ? (
                          <Badge tone="danger">کسری {persian(Math.abs(diff))}</Badge>
                        ) : diff > 0 ? (
                          <Badge tone="success">اضافه {persian(diff)}</Badge>
                        ) : (
                          <Badge tone="neutral">تطابق</Badge>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                }) : <TableEmptyCell colSpan={5} title="کالایی برای شمارش وجود ندارد." />}
              </TableBody>
            </Table>
          )}
          <FormMessage error>{errors.items}</FormMessage>
        </div>

        <Field id="stocktaking-description" name="description" label="شرح">
          <Textarea
            value={form.description}
            rows={2}
            maxLength={500}
            onChange={(event) => change("description", event.target.value)}
          />
        </Field>
        <FormMessage error>{command.error?.message}</FormMessage>
        <Button type="submit" className="w-full" busy={command.busy} disabled={view.lines.length === 0}>
          ثبت انبارگردانی
        </Button>
      </Form>
    </Drawer>
  );
}
