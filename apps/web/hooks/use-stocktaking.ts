"use client";

import { useState } from "react";
import { tehranToday } from "@/lib/native-invoices";
import { isAccountPostable } from "@/lib/account-catalogue";
import { useAccountOptions } from "./use-accounting";
import { useCommand } from "./use-command";
import { usePagedResource } from "./use-paged-resource";
import { useResource } from "./use-resource";
import { useWorkspace } from "./workspace";
import type { StocktakingOptions, StocktakingRow, StocktakingSheetItem, StocktakingSheetResponse } from "@/lib/stocktaking";
import { asciiDigits } from "@/lib/utils";

export interface StocktakingCountLine {
  item: StocktakingSheetItem;
  countedQuantity: string;
  unitCostIrr: string;
}

export function useStocktaking() {
  const workspace = useWorkspace();
  const [editor, setEditor] = useState({ open: false, generation: 0 });

  const options = useResource<StocktakingOptions>(
    workspace.companyPath("accounting/inventory/stocktaking/options"),
  );
  const stocktakings = usePagedResource<StocktakingRow>(
    workspace.companyPath("accounting/inventory/stocktaking"),
  );

  function open() {
    setEditor((current) => ({ open: true, generation: current.generation + 1 }));
  }

  function close() {
    setEditor((current) => ({ ...current, open: false }));
  }

  function onCreated() {
    close();
    stocktakings.firstPage();
    stocktakings.refresh();
  }

  return { options, stocktakings, editor, open, close, onCreated };
}

export function useStocktakingForm(options: StocktakingOptions, onCreated: () => void) {
  const workspace = useWorkspace();
  const [form, setForm] = useState({
    date: tehranToday(),
    warehouseId: options.warehouses[0]?.value ?? "",
    shortageAccountId: "",
    surplusAccountId: "",
    reference: "",
    description: "",
  });
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [costEdits, setCostEdits] = useState<Record<string, string>>({});
  const accounts = useAccountOptions(workspace.company?.id ?? "");
  const accountOptions = [
    { value: "", label: "انتخاب نشده" },
    ...accounts.items
      .filter((item) => isAccountPostable(item))
      .map((item) => ({ value: item.id, label: `${item.code} · ${item.name}` })),
  ];
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitAttempted, setSubmitAttempted] = useState(false);

  const sheetUrl = form.warehouseId
    ? `${workspace.companyPath("accounting/inventory/stocktaking/sheet")}?warehouse_id=${encodeURIComponent(form.warehouseId)}&as_of=${encodeURIComponent(form.date || tehranToday())}`
    : null;
  const sheet = useResource<StocktakingSheetResponse>(sheetUrl);

  const lines: StocktakingCountLine[] = (sheet.data?.items ?? []).map((item) => ({
    item,
    countedQuantity: edits[`${form.warehouseId}:${item.item_id}`] ?? String(item.system_quantity),
    unitCostIrr: costEdits[`${form.warehouseId}:${item.item_id}`] ?? "",
  }));

  function changeCost(itemId: string, unitCostIrr: string) {
    const clean = asciiDigits(unitCostIrr).replace(/[^\d]/g, "");
    setCostEdits((current) => ({ ...current, [`${form.warehouseId}:${itemId}`]: clean }));
  }

  const command = useCommand();

  function change(field: keyof typeof form, value: string) {
    setForm((current) => ({ ...current, [field]: value }));
    setErrors((current) => {
      const next = { ...current };
      delete next[field];
      return next;
    });
  }

  function changeCount(itemId: string, countedQuantity: string) {
    const clean = asciiDigits(countedQuantity).replace(/[^\d]/g, "");
    const key = `${form.warehouseId}:${itemId}`;
    setEdits((current) => ({ ...current, [key]: clean }));
    setErrors((current) => {
      const next = { ...current };
      delete next[`qty-${itemId}`];
      delete next.items;
      return next;
    });
  }

  const summary = lines.reduce(
    (acc, line) => {
      const parsed = Number.parseInt(line.countedQuantity || "0", 10);
      const diff = Number.isNaN(parsed) ? 0 : parsed - line.item.system_quantity;
      if (diff < 0) acc.shortages += 1;
      else if (diff > 0) acc.surpluses += 1;
      return acc;
    },
    { shortages: 0, surpluses: 0 },
  );

  function validate() {
    const next: Record<string, string> = {};
    if (!form.date) next.date = "تاریخ انبارگردانی را انتخاب کنید.";
    if (!form.warehouseId) next.warehouseId = "انبار را انتخاب کنید.";

    let hasVariance = false;
    for (const line of lines) {
      if (line.countedQuantity === "") {
        next[`qty-${line.item.item_id}`] = "تعداد شمارش‌شده را وارد کنید.";
        continue;
      }
      if (!/^\d+$/.test(line.countedQuantity)) {
        next[`qty-${line.item.item_id}`] = "تعداد شمارش‌شده باید عدد صحیح غیرمنفی باشد.";
        continue;
      }
      const counted = Number.parseInt(line.countedQuantity, 10);
      if (counted !== line.item.system_quantity) hasVariance = true;
    }
    if (lines.length > 0 && !hasVariance && !next.items) {
      next.items = "هیچ مغایرتی بین موجودی سیستم و شمارش ثبت نشده است.";
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function save() {
    setSubmitAttempted(true);
    if (!validate()) return;
    const result = await command.run(workspace.companyPath("accounting/inventory/stocktaking"), {
      method: "POST",
      body: {
        date: form.date,
        warehouse_id: form.warehouseId,
        shortage_account_id: form.shortageAccountId || null,
        surplus_account_id: form.surplusAccountId || null,
        reference: form.reference.trim(),
        description: form.description.trim(),
        items: lines.map((line) => ({
          item_id: line.item.item_id,
          counted_quantity: Number.parseInt(line.countedQuantity, 10),
          ...(line.unitCostIrr ? { unit_cost_irr: line.unitCostIrr } : {}),
        })),
      },
    });
    if (result) onCreated();
  }

  return {
    form,
    lines,
    sheet,
    errors,
    command,
    summary,
    submitAttempted,
    accountOptions,
    change,
    changeCount,
    changeCost,
    save,
  };
}
