"use client";

import { useCallback, useMemo, useState } from "react";

export interface UseTableSelectionOptions<Row> {
  getRowId: (row: Row) => string;
  isSelectable?: (row: Row) => boolean;
}

export function useTableSelection<Row>(
  rows: Row[],
  { getRowId, isSelectable }: UseTableSelectionOptions<Row>,
) {
  const [selectedIdList, setSelectedIdList] = useState<string[]>([]);

  const selectableRows = useMemo(
    () => (isSelectable ? rows.filter(isSelectable) : rows),
    [rows, isSelectable],
  );

  const selectableIdSet = useMemo(
    () => new Set(selectableRows.map(getRowId)),
    [selectableRows, getRowId],
  );

  const selectedIdSet = useMemo(
    () => new Set(selectedIdList.filter((id) => selectableIdSet.has(id))),
    [selectedIdList, selectableIdSet],
  );

  const selectedRows = useMemo(
    () => selectableRows.filter((row) => selectedIdSet.has(getRowId(row))),
    [selectableRows, selectedIdSet, getRowId],
  );

  const selectedIds = useMemo(
    () => selectedRows.map(getRowId),
    [selectedRows, getRowId],
  );

  const selectedCount = selectedRows.length;
  const allSelected = selectableRows.length > 0 && selectedCount === selectableRows.length;
  const someSelected = selectedCount > 0 && selectedCount < selectableRows.length;
  const headerChecked: boolean | "indeterminate" = allSelected
    ? true
    : someSelected
      ? "indeterminate"
      : false;

  const isSelected = useCallback(
    (row: Row) => selectedIdSet.has(getRowId(row)),
    [selectedIdSet, getRowId],
  );

  const toggleRow = useCallback(
    (row: Row, nextChecked?: boolean) => {
      if (isSelectable && !isSelectable(row)) return;
      const id = getRowId(row);
      setSelectedIdList((prev) => {
        const has = prev.includes(id);
        const shouldSelect = nextChecked ?? !has;
        if (shouldSelect && !has) return [...prev, id];
        if (!shouldSelect && has) return prev.filter((item) => item !== id);
        return prev;
      });
    },
    [getRowId, isSelectable],
  );

  const toggleAll = useCallback(
    (nextChecked?: boolean) => {
      const shouldSelect = nextChecked ?? !allSelected;
      if (!shouldSelect) {
        setSelectedIdList([]);
        return;
      }
      setSelectedIdList(selectableRows.map(getRowId));
    },
    [allSelected, selectableRows, getRowId],
  );

  const clear = useCallback(() => {
    setSelectedIdList([]);
  }, []);

  const removeIds = useCallback((ids: string[]) => {
    if (!ids.length) return;
    const removeSet = new Set(ids);
    setSelectedIdList((prev) => prev.filter((id) => !removeSet.has(id)));
  }, []);

  return {
    selectedIds,
    selectedRows,
    selectedCount,
    selectableRows,
    allSelected,
    someSelected,
    headerChecked,
    isSelected,
    toggleRow,
    toggleAll,
    clear,
    removeIds,
  };
}
