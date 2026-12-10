"use client";

import { useState, type ReactNode } from "react";
import {
  ArchiveIcon,
  CheckCircleIcon,
  TrashIcon,
  XIcon,
} from "@phosphor-icons/react";
import { Button } from "./button";
import { ConfirmDialog } from "./dialog";
import { cn, persian } from "@/lib/utils";

export interface TableBatchAction<Row = unknown> {
  id: string;
  label: string;
  icon?: ReactNode;
  kind?: "delete" | "approve" | "archive" | "default";
  danger?: boolean;
  disabled?: boolean | ((selectedRows: Row[]) => boolean);
  confirm?: {
    title: string | ((selectedRows: Row[]) => string);
    description?: string | ((selectedRows: Row[]) => string);
    confirmLabel?: string;
  };
  onAction: (selectedRows: Row[]) => void | Promise<void>;
}

export interface TableBatchBarProps<Row = unknown> {
  selectedCount: number;
  selectedRows: Row[];
  onClear: () => void;
  actions: TableBatchAction<Row>[];
  busy?: boolean;
}

const defaultKindIcons = {
  delete: TrashIcon,
  approve: CheckCircleIcon,
  archive: ArchiveIcon,
} as const;

export function TableBatchBar<Row = unknown>({
  selectedCount,
  selectedRows,
  onClear,
  actions,
  busy: externalBusy = false,
}: TableBatchBarProps<Row>) {
  const [runningId, setRunningId] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<TableBatchAction<Row> | null>(null);

  if (selectedCount <= 0 || actions.length === 0) return null;

  const isBusy = externalBusy || runningId !== null;

  async function runAction(action: TableBatchAction<Row>) {
    setRunningId(action.id);
    try {
      await action.onAction(selectedRows);
    } finally {
      setRunningId(null);
    }
  }

  function handleActionClick(action: TableBatchAction<Row>) {
    if (isBusy) return;
    if (action.confirm || action.danger || action.kind === "delete") {
      setConfirming(action);
      return;
    }
    void runAction(action);
  }

  const confirmTitle = confirming
    ? typeof confirming.confirm?.title === "function"
      ? confirming.confirm.title(selectedRows)
      : confirming.confirm?.title ??
        `آیا از انجام این عملیات روی ${persian(selectedCount)} ردیف انتخاب‌شده مطمئن هستید؟`
    : "";

  const confirmDescription = confirming?.confirm?.description
    ? typeof confirming.confirm.description === "function"
      ? confirming.confirm.description(selectedRows)
      : confirming.confirm.description
    : undefined;

  return (
    <>
      <div
        role="region"
        aria-label="عملیات گروهی ردیف‌های انتخاب‌شده"
        className="flex flex-wrap items-center justify-between gap-2.5 border-b border-primary/20 bg-primary-soft/60 px-3.5 py-2.5 motion-safe:animate-fade-in"
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center rounded-lg bg-primary px-2.5 py-1 text-xs font-medium text-white tabular-nums">
            {persian(selectedCount)} ردیف انتخاب شده
          </span>
          <Button
            type="button"
            variant="ghost"
            disabled={isBusy}
            onClick={onClear}
            className="h-8 gap-1 px-2 text-xs text-muted hover:text-foreground"
          >
            <XIcon size={14} aria-hidden />
            لغو انتخاب
          </Button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {actions.map((action) => {
            const isDanger = Boolean(action.danger || action.kind === "delete");
            const actionDisabled =
              isBusy ||
              (typeof action.disabled === "function"
                ? action.disabled(selectedRows)
                : Boolean(action.disabled));
            const DefaultIcon =
              action.kind && action.kind !== "default"
                ? defaultKindIcons[action.kind]
                : null;

            return (
              <Button
                key={action.id}
                type="button"
                variant={isDanger ? "danger" : action.kind === "approve" ? "primary" : "secondary"}
                disabled={actionDisabled}
                busy={runningId === action.id}
                onClick={() => handleActionClick(action)}
                className={cn(
                  "h-9 gap-1.5 px-3 text-xs",
                  isDanger && "bg-danger-soft text-danger hover:bg-danger hover:text-white border border-danger/20",
                )}
              >
                {action.icon ?? (DefaultIcon ? <DefaultIcon size={15} aria-hidden /> : null)}
                <span>{action.label}</span>
              </Button>
            );
          })}
        </div>
      </div>

      <ConfirmDialog
        open={confirming !== null}
        onOpenChange={(open) => {
          if (!open && !isBusy) setConfirming(null);
        }}
        title={confirmTitle}
        confirmLabel={confirming?.confirm?.confirmLabel ?? confirming?.label ?? "تأیید"}
        busy={runningId !== null}
        onConfirm={async () => {
          if (!confirming) return;
          const target = confirming;
          await runAction(target);
          setConfirming(null);
        }}
      >
        {confirmDescription ? (
          <p className="text-sm text-muted">{confirmDescription}</p>
        ) : (
          <p className="text-sm text-muted">
            این عملیات روی {persian(selectedCount)} مورد انتخاب‌شده اجرا می‌شود.
          </p>
        )}
      </ConfirmDialog>
    </>
  );
}
