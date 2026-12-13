"use client";

import type { Key, ReactNode } from "react";
import { PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { ActionTooltip } from "@/components/ui/tooltip";
import { cn, persian } from "@/lib/utils";

export interface EditableRowListProps<T> {
  /** Section title shown at the top of the list. */
  title: string;
  /** Current array of row items. */
  items: readonly T[];
  /** Stable React key extractor; defaults to array index. */
  getKey?: (item: T, index: number) => Key;
  /** Renders the fields/content inside each row card. */
  renderRow: (item: T, index: number) => ReactNode;
  /** Custom label for each row header; defaults to `ردیف {persian(index + 1)}`. */
  rowTitle?: (item: T, index: number) => string;
  /** Callback when the icon-only add button is clicked. */
  onAdd?: () => void;
  /** Accessible label & tooltip for the add icon button; defaults to `افزودن ردیف`. */
  addLabel?: string;
  /** Disables the add button. */
  addDisabled?: boolean;
  /** Whether the add button is shown; defaults to true when `onAdd` is provided. */
  canAdd?: boolean;
  /** Callback when a row's icon-only delete button is clicked. */
  onRemove?: (item: T, index: number) => void;
  /** Accessible label & tooltip for the delete icon button; defaults to `حذف {rowTitle}`. */
  removeLabel?: (item: T, index: number) => string;
  /** Whether the delete button is shown for a row; defaults to true when `onRemove` is provided. */
  canRemove?: boolean | ((item: T, index: number) => boolean);
  /** Disables the delete button for a row. */
  removeDisabled?: boolean | ((item: T, index: number) => boolean);
  /** Disables all form controls inside each row's `<fieldset>`. */
  rowDisabled?: boolean;
  /** Optional extra controls rendered in the header (e.g. template selector or settings link). */
  headerExtra?: ReactNode;
  /** Shows `(N ردیف)` next to the title; defaults to true. */
  showCount?: boolean;
  /** Message displayed in a dashed box when `items` is empty. */
  emptyText?: string;
  /** Optional footer content rendered below the rows (e.g. totals summary). */
  footer?: ReactNode;
  /** Optional wrapper class name. */
  className?: string;
  /** Optional class name for each row card `<fieldset>`. */
  rowClassName?: string;
}

/**
 * Shared dynamic row-list component with a unified card-row layout and
 * icon-only add (`PlusIcon`) and delete (`TrashIcon`) buttons.
 */
export function EditableRowList<T>({
  title,
  items,
  getKey,
  renderRow,
  rowTitle,
  onAdd,
  addLabel = "افزودن ردیف",
  addDisabled = false,
  canAdd = true,
  onRemove,
  removeLabel,
  canRemove = true,
  removeDisabled = false,
  rowDisabled = false,
  headerExtra,
  showCount = true,
  emptyText,
  footer,
  className,
  rowClassName,
}: EditableRowListProps<T>) {
  const showAdd = Boolean(onAdd) && canAdd;

  return (
    <div className={cn("space-y-3", className)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium text-foreground">{title}</span>
          {showCount && (
            <span className="text-xs text-muted tabular-nums">
              ({persian(items.length)} ردیف)
            </span>
          )}
        </div>
        {(headerExtra || showAdd) && (
          <div className="flex flex-wrap items-center gap-2">
            {headerExtra}
            {showAdd && (
              <ActionTooltip content={addLabel}>
                <Button
                  type="button"
                  variant="soft"
                  className="size-9 min-h-9 min-w-9 p-0"
                  aria-label={addLabel}
                  disabled={addDisabled}
                  onClick={onAdd}
                >
                  <PlusIcon size={18} weight="bold" aria-hidden />
                </Button>
              </ActionTooltip>
            )}
          </div>
        )}
      </div>

      {items.length === 0 ? (
        emptyText ? (
          <div className="rounded-control border border-dashed border-border py-6 text-center text-xs text-muted">
            {emptyText}
          </div>
        ) : null
      ) : (
        <div className="space-y-3">
          {items.map((item, index) => {
            const label = rowTitle ? rowTitle(item, index) : `ردیف ${persian(index + 1)}`;
            const showRemove =
              Boolean(onRemove) &&
              (typeof canRemove === "function" ? canRemove(item, index) : canRemove);
            const isRemoveDisabled =
              typeof removeDisabled === "function"
                ? removeDisabled(item, index)
                : removeDisabled;
            const deleteTitle = removeLabel
              ? removeLabel(item, index)
              : `حذف ${label}`;

            return (
              <fieldset
                key={getKey ? getKey(item, index) : index}
                disabled={rowDisabled}
                className={cn(
                  "min-w-0 space-y-3 rounded-panel border border-border bg-surface p-3.5",
                  rowClassName,
                )}
              >
                <legend className="sr-only">{label}</legend>
                <div className="flex items-center justify-between gap-2 border-b border-border/70 pb-2">
                  <span className="text-sm font-medium text-foreground">{label}</span>
                  {showRemove && onRemove && (
                    <ActionTooltip content={deleteTitle}>
                      <Button
                        type="button"
                        variant="ghost"
                        className="size-8 min-h-8 min-w-8 p-0 text-muted hover:bg-danger-soft hover:text-danger [&>svg]:text-current"
                        disabled={isRemoveDisabled}
                        aria-label={deleteTitle}
                        onClick={() => onRemove(item, index)}
                      >
                        <TrashIcon size={17} aria-hidden />
                      </Button>
                    </ActionTooltip>
                  )}
                </div>
                {renderRow(item, index)}
              </fieldset>
            );
          })}
        </div>
      )}

      {footer}
    </div>
  );
}
