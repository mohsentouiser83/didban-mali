import type { StudioWidget } from '@/lib/api/report-studio';

// 120 columns allow the approved fifths, quarters, thirds and halves without rounding.
export const layoutColumns = 120;
export const widgetWidths = [24, 30, 40, 60, 80, 90, 120] as const;
export const widgetWidthLabels = ['۱/۵', '۱/۴', '۱/۳', '۱/۲', '۲/۳', '۳/۴', 'تمام عرض'];

export function gridColumns(widgets: StudioWidget[]) {
  const end = Math.max(0, ...widgets.map((widget) => widget.placement ? widget.placement.column + widget.placement.column_span : 0));
  // Earlier saved dashboards use 12-column coordinates.
  return end > 12 ? Math.max(layoutColumns, end) : end > 0 ? 12 : layoutColumns;
}

export function widgetWidth(widget: StudioWidget, columns: number) {
  if (!widget.placement) return layoutColumns;
  const scaled = widget.placement.column_span / columns * layoutColumns;
  return widgetWidths.reduce((closest, width) => Math.abs(width - scaled) < Math.abs(closest - scaled) ? width : closest, widgetWidths[0] as number);
}

export function packWidgets(widgets: StudioWidget[], widths?: number[]): StudioWidget[] {
  const columns = gridColumns(widgets);
  let row = 0, column = 0, rowHeight = 1;
  return widgets.map((widget, index) => {
    const width = widths?.[index] ?? widgetWidth(widget, columns);
    const height = Math.min(3, Math.max(1, widget.placement?.row_span ?? 1));
    if (column + width > layoutColumns) { row += rowHeight; column = 0; rowHeight = 1; }
    const placement = { row, column, row_span: height, column_span: width };
    column += width; rowHeight = Math.max(rowHeight, height);
    return { ...widget, placement };
  });
}

export function widgetGridStyle(widget: StudioWidget, columns: number) {
  return widget.placement ? { gridColumn: `${widget.placement.column + 1} / span ${widget.placement.column_span}`, gridRow: `${widget.placement.row + 1} / span ${widget.placement.row_span}` } : { gridColumn: `1 / ${columns + 1}` };
}
