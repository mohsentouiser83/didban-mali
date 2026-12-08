import { resolveImportedColumnIndex, type ParsedTableImport } from "@/components/ui/table";
import type { InventoryCatalogue, InventoryItemKind } from "@/lib/inventory";

type CatalogueInput = {
  name: string;
  item_kind?: InventoryItemKind;
  base_unit?: string;
  is_vat_subject?: boolean;
};

export interface InventoryImportRow {
  row: number;
  name: string;
  body?: CatalogueInput;
  error?: string;
}

export function previewInventoryCatalogue(
  file: ParsedTableImport,
  entity: InventoryCatalogue,
  existing: { name: string }[],
): InventoryImportRow[] {
  const clean = (value: string) => value.trim().replaceAll("ي", "ی").replaceAll("ك", "ک");
  const headers = file.headers.map((value) => clean(value).toLowerCase());
  const find = (fieldKey: string, labels: string[]) => {
    const mapped = file.columnMapping?.[fieldKey];
    if (mapped) {
      const idx = file.headers.indexOf(mapped);
      if (idx >= 0) return idx;
    }
    const exact = headers.findIndex((value) => labels.includes(value));
    if (exact >= 0) return exact;
    return resolveImportedColumnIndex(file, fieldKey, labels);
  };
  const names = new Set(existing.map((row) => clean(row.name)));
  const nameIndex = find("name", ["نام کالا", "نام انبار", "نام", "عنوان", "name"]);
  const kindIndex = find("item_kind", ["نوع", "نوع قلم", "item_kind"]);
  const unitIndex = find("base_unit", ["واحد", "واحد پایه", "base_unit"]);
  const vatIndex = find("is_vat_subject", ["ارزش افزوده", "مشمول ارزش افزوده", "مشمول مالیات بر ارزش افزوده", "vat", "is_vat_subject"]);

  const parseVat = (raw: string): boolean | null => {
    const v = raw.toLowerCase();
    if (!v || ["خیر", "نه", "غیرمشمول", "ندارد", "معاف", "false", "0", "no"].includes(v)) return false;
    if (["بله", "آری", "مشمول", "دارد", "true", "1", "yes", "10", "۱۰"].includes(v)) return true;
    return null;
  };

  return file.rows.map((row, index) => {
    const read = (column: number) => column < 0 ? "" : clean(String(row[column] ?? ""));
    const name = read(nameIndex);
    const rawKind = read(kindIndex);
    const kind: InventoryItemKind | null = !rawKind || rawKind === "goods" || rawKind === "کالا" ? "goods"
      : rawKind === "service" || rawKind === "خدمت" ? "service" : null;
    const baseUnit = read(unitIndex) || "عدد";
    const vatSubject = vatIndex < 0 ? false : parseVat(read(vatIndex));
    let error = "";
    if (!name || name.length > 150) error = "نام باید ۱ تا ۱۵۰ نویسه باشد.";
    else if (names.has(name)) error = "نام در فهرست فعلی یا فایل تکراری است.";
    else if (entity === "items" && !kind) error = "نوع قلم باید کالا یا خدمت باشد.";
    else if (entity === "items" && baseUnit.length > 40) error = "واحد پایه بیش از ۴۰ نویسه است.";
    else if (entity === "items" && vatSubject === null) error = "مشمولیت ارزش افزوده باید بله/مشمول یا خیر/غیرمشمول باشد.";
    if (error) return { row: index + 1, name, error };
    names.add(name);

    const body: CatalogueInput = entity === "items" && kind
      ? { name, item_kind: kind, base_unit: baseUnit, ...(vatIndex >= 0 ? { is_vat_subject: vatSubject ?? false } : {}) }
      : { name };
    return { row: index + 1, name, body };
  });
}
