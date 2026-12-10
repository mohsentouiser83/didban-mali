import { toast } from "sonner";
import { jalaliToIso } from "./date-utils";
import { persian } from "./utils";

/** Normalize Persian and Arabic-Indic digits to ASCII digits. */
export function normalizeImportDigits(raw: unknown): string {
  return String(raw ?? "")
    .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .trim();
}

/** Parse a numeric cell from Excel (supports Persian digits, commas, and currency suffixes). */
export function parseImportNumber(raw: unknown): number {
  const cleaned = normalizeImportDigits(raw)
    .replace(/[,،\s]/g, "")
    .replace(/(ریال|تومان|IRR|TOMAN)/gi, "");
  if (!cleaned) return NaN;
  return Number(cleaned);
}

/** Parse an Excel cell as an ISO date (YYYY-MM-DD), supporting Gregorian, Jalali, and Excel serial dates. */
export function parseImportDate(raw: unknown): string | null {
  if (typeof raw === "number" && Number.isFinite(raw) && raw > 20000 && raw < 80000) {
    // Excel 1900 date serial
    const utcDays = Math.floor(raw - 25569);
    const d = new Date(utcDays * 86400 * 1000);
    if (!Number.isNaN(d.getTime())) return d.toISOString().slice(0, 10);
  }
  const text = normalizeImportDigits(raw);
  if (!text) return null;
  const isoMatch = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})/.exec(text);
  if (isoMatch) {
    const y = Number(isoMatch[1]);
    if (y >= 1900) {
      return `${isoMatch[1]}-${isoMatch[2].padStart(2, "0")}-${isoMatch[3].padStart(2, "0")}`;
    }
    return jalaliToIso(`${isoMatch[1]}/${isoMatch[2]}/${isoMatch[3]}`);
  }
  return jalaliToIso(text);
}

/** Execute a batch of row/document import requests and surface a consistent toast summary. */
export async function runBatchImport<T>(
  items: T[],
  submit: (item: T) => Promise<void>,
  itemLabel: string,
  onDone?: () => void,
): Promise<{ succeeded: number; failed: number }> {
  if (!items.length) {
    toast.error(`هیچ ردیف معتبری برای ثبت ${itemLabel} در فایل یافت نشد.`);
    return { succeeded: 0, failed: 0 };
  }
  let succeeded = 0;
  let failed = 0;
  let firstError = "";
  for (const item of items) {
    try {
      await submit(item);
      succeeded++;
    } catch (err) {
      failed++;
      if (!firstError && err instanceof Error) firstError = err.message;
    }
  }
  if (succeeded > 0) {
    onDone?.();
    toast.success(`${persian(succeeded)} ${itemLabel} با موفقیت ثبت شد.`);
  }
  if (failed > 0) {
    toast.error(
      firstError
        ? `${persian(failed)} ${itemLabel} ثبت نشد: ${firstError}`
        : `${persian(failed)} ${itemLabel} با خطا مواجه شد.`,
    );
  }
  return { succeeded, failed };
}
