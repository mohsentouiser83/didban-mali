"use client";

import { notify } from "@/components/ui/sonner";
import { persian } from "@/lib/utils";

export interface BatchRowActionResult<Row> {
  succeeded: Row[];
  failed: Row[];
  succeededIds: string[];
  firstError: string;
}

/**
 * Execute an async action across multiple selected table rows,
 * surfacing a consistent Persian toast summary and returning succeeded/failed rows.
 */
export async function runBatchRowAction<Row>(
  rows: Row[],
  execute: (row: Row) => Promise<unknown>,
  options: {
    getId?: (row: Row) => string;
    itemLabel: string;
    verb?: string;
    onDone?: () => void;
  },
): Promise<BatchRowActionResult<Row>> {
  const { getId, itemLabel, verb = "حذف", onDone } = options;
  const succeeded: Row[] = [];
  const failed: Row[] = [];
  const succeededIds: string[] = [];
  let firstError = "";

  for (const row of rows) {
    try {
      await execute(row);
      succeeded.push(row);
      if (getId) succeededIds.push(getId(row));
    } catch (err) {
      failed.push(row);
      if (!firstError && err instanceof Error) firstError = err.message;
    }
  }

  if (succeeded.length > 0) {
    onDone?.();
    notify.success(`${persian(succeeded.length)} ${itemLabel} با موفقیت ${verb} شد.`);
  }
  if (failed.length > 0) {
    notify.error(
      firstError
        ? `${persian(failed.length)} ${itemLabel} ${verb} نشد: ${firstError}`
        : `${persian(failed.length)} ${itemLabel} با خطا مواجه شد.`,
    );
  }

  return { succeeded, failed, succeededIds, firstError };
}
