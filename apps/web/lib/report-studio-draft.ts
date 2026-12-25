import { amountKeys, type StudioDefinition, type StudioWidget } from '@/lib/api/report-studio';
import { toPersianDigits } from '@/lib/format';

export type DraftWidget = StudioWidget & { editorId: number };
export type ReportDraft = Omit<StudioDefinition, 'widgets'> & { widgets: DraftWidget[] };

export function nextWidgetId(widgets: DraftWidget[]) {
  return Math.max(0, ...widgets.map(widget => widget.editorId)) + 1;
}

export function newSection(number: number, editorId: number): DraftWidget {
  return {
    editorId,
    title: `بخش گزارش ${toPersianDigits(String(number))}`, source: null, chart: 'table', section: 0,
    columns: [...amountKeys], branch_ids: [], status: null, group_by: null, pivot_by: null, formula: null,
  };
}

export function editableReport(initial: StudioDefinition): ReportDraft {
  if (!initial.source && !initial.widgets.length) return { ...initial, widgets: [newSection(1, 1)] };
  // Older definitions inherited their source. Resolve it once, before a section can move.
  return {
    ...initial,
    // Only a legacy report without sections has an independent report source.
    source: initial.widgets.length ? '' : initial.source,
    widgets: initial.widgets.map((widget, index) => ({ ...widget, editorId: index + 1, source: widget.source ?? initial.source })),
  };
}

export function reportDefinition(draft: ReportDraft): StudioDefinition {
  // The API uses the first source for the report basis. Each section carries its own source.
  const widgets = draft.widgets.map(widget => {
    const payload: StudioWidget & { editorId?: number } = { ...widget };
    delete payload.editorId;
    return payload;
  });
  return { ...draft, widgets, source: widgets[0]?.source ?? draft.source };
}

export function sectionPreview(companyId: string, report: StudioDefinition, widget?: StudioWidget) {
  // Each section uses its own source even when editing the first section changes the report's basis.
  const definition = {
    ...report,
    title: report.title.trim() || widget?.title || 'پیش‌نمایش گزارش',
    ...(widget && { source: widget.source ?? '', widgets: [widget] }),
  };
  const data = widget ? { ...definition, widgets: [{ ...widget, placement: null }] } : definition;
  return { definition, key: `studio-preview:${companyId}:${JSON.stringify(data)}` };
}
