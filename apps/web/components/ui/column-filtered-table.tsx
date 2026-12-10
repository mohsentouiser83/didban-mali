"use client";

import {
  cloneElement,
  isValidElement,
  useCallback,
  useState,
  type ReactElement,
  type ReactNode,
} from "react";
import { useTableColumnFilters } from "@/hooks/use-table-column-filters";
import { useTableSelection } from "@/hooks/use-table-selection";
import { Pagination } from "./pagination";
import {
  Table,
  TableBody,
  TableEmptyCell,
  TableHead,
  TableHeader,
  TableRow,
  TableSelectAllHead,
  TableSelectCell,
  type TableBatchAction,
  type TableRowProps,
  type ParsedTableImport,
  type TableImportFieldDef,
  type TableImportTarget,
} from "./table";
import type { ColumnFilterConfig } from "./table-column-filter";

export interface ListColumn<Row> {
  label: string;
  value?: (row: Row) => string;
  numeric?: boolean;
  srOnly?: boolean;
}

const pageSize = 25;

export function ColumnFilteredTable<Row>({
  label, columns, rows, renderRow, emptyTitle, initialFilters,
  onOpenImport, onImport, importTarget, importFields, importPersistsSource,
  batchSelection,
}: {
  label: string;
  columns: ListColumn<Row>[];
  rows: Row[];
  renderRow: (row: Row) => ReactNode;
  emptyTitle: string;
  onOpenImport?: () => void;
  onImport?: (data: ParsedTableImport) => void | Promise<void>;
  importTarget?: TableImportTarget;
  importFields?: TableImportFieldDef[];
  importPersistsSource?: boolean;
  initialFilters?: Partial<Record<number, ColumnFilterConfig>>;
  batchSelection?: {
    getRowId: (row: Row) => string;
    isSelectable?: (row: Row) => boolean;
    actions: TableBatchAction<Row>[];
    busy?: boolean;
  };
}) {
  const [requestedPage, setPage] = useState(0);
  const valueColumns = Object.fromEntries(columns.flatMap(({ label, value }) => value ? [[label, value]] : []));
  const filters = useTableColumnFilters<Row, string>(
    rows, valueColumns,
    Object.fromEntries(columns.flatMap(({ label }, index) => {
      const filter = initialFilters?.[index];
      return filter ? [[label, filter]] : [];
    })),
  );
  const page = Math.min(requestedPage, Math.max(0, Math.ceil(filters.rows.length / pageSize) - 1));
  const pageRows = filters.rows.slice(page * pageSize, (page + 1) * pageSize);

  const fallbackGetId = useCallback((row: Row) => {
    const id = (row as Record<string, unknown>)?.id;
    return id !== undefined && id !== null ? String(id) : "";
  }, []);

  const selection = useTableSelection(pageRows, {
    getRowId: batchSelection?.getRowId ?? fallbackGetId,
    isSelectable: batchSelection?.isSelectable,
  });

  const hasBatch = Boolean(batchSelection);

  return (
    <>
      <Table
        title={label}
        onOpenImport={onOpenImport}
        onImport={onImport}
        importTarget={importTarget}
        importFields={importFields}
        importPersistsSource={importPersistsSource}
        columnControls={false}
        aria-label={label}
        batchSelection={
          batchSelection
            ? {
                selectedCount: selection.selectedCount,
                selectedRows: selection.selectedRows,
                onClear: selection.clear,
                actions: batchSelection.actions.map((action) => ({
                  ...action,
                  onAction: async (selected: Row[]) => {
                    await action.onAction(selected);
                    selection.clear();
                  },
                })),
                busy: batchSelection.busy,
              }
            : undefined
        }
      >
        <TableHeader sticky>
          <TableRow>
            {hasBatch && (
              <TableSelectAllHead
                checked={selection.headerChecked}
                onCheckedChange={(checked) => selection.toggleAll(checked)}
                disabled={selection.selectableRows.length === 0}
              />
            )}
            {columns.map(({ label, numeric, srOnly, value }) => (
              <TableHead
                key={label}
                numeric={numeric}
                columnFilter={value ? filters.bind(label, () => setPage(0)) : undefined}
              >
                <span className={srOnly ? "sr-only" : undefined}>{label}</span>
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {pageRows.length ? pageRows.map((row) => {
            const rendered = renderRow(row);
            if (!hasBatch || !isValidElement<TableRowProps>(rendered)) {
              return rendered;
            }
            const canSelectRow =
              !batchSelection?.isSelectable || batchSelection.isSelectable(row);
            const rowSelected = selection.isSelected(row);
            const rowElement = rendered as ReactElement<TableRowProps>;
            return cloneElement(rowElement, {
              selected: rowElement.props.selected ?? rowSelected,
              children: (
                <>
                  <TableSelectCell
                    selectable={canSelectRow}
                    checked={rowSelected}
                    onCheckedChange={(checked) => selection.toggleRow(row, checked)}
                  />
                  {rowElement.props.children}
                </>
              ),
            });
          }) : (
            <TableEmptyCell colSpan={columns.length + (hasBatch ? 1 : 0)} title={rows.length ? "ردیفی با این فیلترها پیدا نشد" : emptyTitle} />
          )}
        </TableBody>
      </Table>
      <Pagination page={page} total={filters.rows.length} pageSize={pageSize}
        onPrevious={() => setPage(page - 1)} onNext={() => setPage(page + 1)} />
    </>
  );
}
